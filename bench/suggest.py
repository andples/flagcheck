#!/usr/bin/env python3
"""A2: suggest-then-diff baseline. EXPERIMENT ONLY.

Asks the same model, with the same request layout as flagcheck (system
prompt, cached document block, a batch of paragraphs with ids), to return
each paragraph with its spelling and grammar errors corrected, then diffs
each rewrite against the original paragraph source at word level. Every
changed region becomes a flag on the original span; a pure insertion flags
the token before it (or after it, at the start of a paragraph).

This is what rewrite-based checkers do (textLSP, lm-writing-tool). It lives
here, calling the API directly, and NOT in the language server or CLI: the
editor must never be able to produce corrections.

Matches fc-b4: batch 4, effort medium, thinking off, max_tokens 8000,
document context, first batch per paper alone (writes the cache), then
4 requests at a time. flagcheck's anchoring and shape filters do not apply
(they belong to flag-only); score.py applies the shared markup filter.

Writes bench/runs/<run>/<tag>-rN/{clean,injected}/<paper>.jsonl (flags),
.../logs/<variant>/<paper>.jsonl (raw replies, usage) and
.../rewrites/<variant>/<paper>.jsonl (original and rewrite per paragraph).

Usage: bench/suggest.py RUN [--tag sg-b4] [--repeats 1] [--context paragraph] [--corpus NAME]
       bench/suggest.py RUN --summary [--tag sg-b4]   (edit-rate metrics)
       bench/suggest.py RUN --rediff [--tag sg-b4]    (re-diff saved rewrites)
Needs ANTHROPIC_API_KEY.
"""

import argparse
import concurrent.futures as cf
import datetime
import difflib
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run import FLAGCHECK, commit, usage_totals, write  # noqa: E402
from score import corpus, load, mask_filter, overlaps  # noqa: E402

ROOT = Path(__file__).resolve().parent
RUNS = ROOT / "runs"
API = "https://api.anthropic.com/v1/messages"
API_VERSION = "2026-10-21"
MODEL = "claude-haiku-5-5"
# Set by --backend openai: {"url", "model", "key", "extra"} for an
# OpenAI-compatible server (llama.cpp, vLLM, ...). None = Anthropic.
OPENAI: dict | None = None
BATCH = 4
CONCURRENCY = 4
MAX_TOKENS = 8000
SUGGEST_PROMPT_VERSION = 1

# Same scope rules as flagcheck's prompt v2 (server/src/prompt.rs); only the
# task and the output differ.
SYSTEM = """\
You correct spelling and grammar errors.

You receive the source of a document (Markdown, LaTeX or Typst) and a list of \
paragraphs to check, each with an id. Correct errors only in those paragraphs. \
The rest of the document is context: use it to learn the author's terms, \
names, notation and spelling variety (for example British or American).

Correct only clear errors that a careful copy editor would fix: misspellings, \
wrong word forms, subject-verb agreement, tense, articles, prepositions, \
missing, doubled or extra words, and clearly wrong punctuation. Do not change \
style, tone, wording preferences, sentence length, passive voice, or anything \
that is acceptable as written. Technical terms, names, acronyms, code \
identifiers and notation are not errors. British and American spellings are \
both correct; never change one into the other. Change a word choice only when \
the word is clearly wrong (for example a confused homophone), never because \
another word would be better. When unsure, leave the text as it is.

Markup is not prose. Never change anything inside commands, maths, code, \
citations, labels, references, URLs or comments.

Return every listed paragraph:
- paragraph: its id.
- text: the paragraph source with only its spelling and grammar errors \
corrected. Change nothing else: keep all markup, line breaks and wording \
exactly as they are. If the paragraph has no errors, return it unchanged."""

SCHEMA = {
    "type": "object",
    "properties": {
        "paragraphs": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"paragraph": {"type": "integer"}, "text": {"type": "string"}},
                "required": ["paragraph", "text"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["paragraphs"],
    "additionalProperties": False,
}


def body(document: str | None, paragraphs: list[tuple[int, str]], fmt: str) -> dict:
    check = f"Check these {fmt} paragraphs:\n" + "".join(
        f'<paragraph id="{i}">\n{t}\n</paragraph>\n' for i, t in paragraphs
    )
    if OPENAI is not None:
        # Same layout as flagcheck's OpenAI-compatible backend
        # (server/src/backend/openai.rs): document block, blank line, check.
        user = (f'<document format="{fmt}">\n{document}\n</document>\n\n' if document is not None else "") + check
        return {
            "model": OPENAI["model"],
            "max_tokens": MAX_TOKENS,
            "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}],
            "response_format": {"type": "json_schema",
                                "json_schema": {"name": "paragraphs", "strict": True, "schema": SCHEMA}},
            **OPENAI["extra"],
        }
    content = [{"type": "text", "text": check}]
    if document is not None:
        content.insert(0, {
            "type": "text",
            "text": f'<document format="{fmt}">\n{document}\n</document>',
            "cache_control": {"type": "ephemeral"},
        })
    return {
        "model": MODEL,
        "max_tokens": MAX_TOKENS,
        "system": [{"type": "text", "text": SYSTEM}],
        "messages": [{"role": "user", "content": content}],
        "output_config": {"format": {"type": "json_schema", "schema": SCHEMA}, "effort": "medium"},
        "thinking": {"type": "disabled"},
    }


def call(req: dict) -> dict:
    data = json.dumps(req).encode()
    if OPENAI is not None:
        url, headers = OPENAI["url"], {"content-type": "application/json"}
        if OPENAI["key"]:
            headers["authorization"] = f"Bearer {OPENAI['key']}"
    else:
        url = API
        headers = {"x-api-key": os.environ["ANTHROPIC_API_KEY"], "anthropic-version": API_VERSION,
                   "content-type": "application/json"}
    for attempt in range(6):
        r = urllib.request.Request(url, data=data, headers=headers)
        try:
            with urllib.request.urlopen(r, timeout=1800) as resp:
                return json.loads(resp.read())
        except urllib.error.HTTPError as e:
            if e.code in (429, 529) or e.code >= 500:
                time.sleep(1 << attempt)
                continue
            raise RuntimeError(f"anthropic {e.code}: {e.read()[:300]!r}") from None
        except (urllib.error.URLError, TimeoutError):
            time.sleep(1 << attempt)
    raise RuntimeError("anthropic: retries exhausted")


# --- diff --------------------------------------------------------------------

TOKEN = re.compile(r"\S+")

# JSON escape slips: the model writes "\ref" inside a JSON string, which
# decodes to a carriage return + "ef". Seen in A2 run 1 (4 paragraphs).
SLIPS = {"\r": "r", "\t": "t", "\f": "f", "\b": "b", "\n": "n"}


def repair(orig: str, new: str) -> tuple[str, int]:
    """Undo escape slips where the original has backslash + letter + word.
    Returns the repaired rewrite and the number of repairs."""
    n = 0

    def fix(m: re.Match) -> str:
        nonlocal n
        cand = "\\" + SLIPS[m.group(1)] + m.group(2)
        if cand in orig:
            n += 1
            return cand
        return m.group(0)

    return re.sub(r"([\r\t\f\b\n])([A-Za-z]+)", fix, new), n


def regions(orig: str, new: str) -> list[dict]:
    """Word-level diff. Returns changed regions as char offsets into orig,
    with the number of original and rewritten tokens involved."""
    a = [(m.start(), m.end(), m.group()) for m in TOKEN.finditer(orig)]
    b = [m.group() for m in TOKEN.finditer(new)]
    sm = difflib.SequenceMatcher(None, [t for *_, t in a], b, autojunk=False)
    out = []
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == "equal" or not a:
            continue
        if op == "insert":
            k = i1 - 1 if i1 > 0 else 0
            s, e = a[k][0], a[k][1]
        else:
            s, e = a[i1][0], a[i2 - 1][1]
        out.append({"start": s, "end": e, "old": i2 - i1, "new": j2 - j1, "op": op,
                    "to": " ".join(b[j1:j2])})
    return out


def flags_from_rows(raw: bytes, rows: list[dict]) -> tuple[list[dict], int]:
    """Diff every rewrite (after repairing escape slips) into flags."""
    flags, repairs = [], 0
    for row in rows:
        orig, base = row["original"], row["start"]
        new, n = repair(orig, row["rewrite"])
        repairs += n
        rs = regions(orig, new)
        row["changed"] = bool(rs)
        for r in rs:
            s = base + len(orig[: r["start"]].encode())
            e = base + len(orig[: r["end"]].encode())
            flags.append({"start": s, "end": e, "quote": raw[s:e].decode(), "category": f"suggest-{r['op']}",
                          "old_words": r["old"], "new_words": r["new"], "to": r["to"]})
    flags.sort(key=lambda f: f["start"])
    return flags, repairs


def run_paper(src: Path, out: Path, log: Path, rew: Path, context: str = "document") -> dict:
    t0 = time.time()
    raw = src.read_bytes()
    text = raw.decode()
    seg = json.loads(subprocess.run([FLAGCHECK, "segment", src], capture_output=True, check=True).stdout)
    pars = seg["paragraphs"]
    ids = list(range(len(pars)))
    ptext = {i: raw[s:e].decode() for i, (s, e) in enumerate(pars)}
    batches = [ids[k : k + BATCH] for k in range(0, len(ids), BATCH)]
    fmt = seg["lang"]
    doc = text if context == "document" else None

    def one(chunk: list[int]) -> tuple[list[int], dict]:
        return chunk, call(body(doc, [(i, ptext[i]) for i in chunk], fmt))

    results = [one(batches[0])] if batches else []
    with cf.ThreadPoolExecutor(CONCURRENCY) as ex:
        results += list(ex.map(one, batches[1:]))

    logs, rows = [], []
    for chunk, resp in results:
        err = None
        if OPENAI is not None:
            choice = (resp.get("choices") or [{}])[0]
            reply = (choice.get("message") or {}).get("content") or ""
            if choice.get("finish_reason") == "length":
                err = "max_tokens"
        else:
            reply = "".join(b.get("text", "") for b in resp.get("content", []) if b.get("type") == "text")
            if resp.get("stop_reason") in ("max_tokens", "refusal"):
                err = resp["stop_reason"]
        try:
            got = {p["paragraph"]: p["text"] for p in json.loads(reply)["paragraphs"]}
        except (ValueError, KeyError, TypeError):
            got, err = {}, err or "unparsable"
        logs.append({"file": src.name, "paragraphs": chunk, "usage": [resp.get("usage")], "raw": [reply],
                     "error": err, "missing": [i for i in chunk if i not in got],
                     "extra": [i for i in got if i not in chunk]})
        for i in chunk:
            orig = ptext[i]
            new = got.get(i, orig)  # missing paragraph = unchanged (logged)
            rows.append({"paragraph": i, "start": pars[i][0], "missing": i not in got,
                         "original": orig, "rewrite": new})
    flags, repairs = flags_from_rows(raw, rows)
    write(out, flags)
    write(log, logs)
    write(rew, rows)
    errors = sum(1 for l in logs if l["error"])
    missing = sum(len(l["missing"]) for l in logs)
    return {"seconds": round(time.time() - t0, 1), "flags": len(flags), "requests": len(logs),
            "errors": errors, "missing_paragraphs": missing, "escape_repairs": repairs}


def rediff(run_dir: Path, tag: str) -> dict:
    """Recompute flags from saved rewrites (no API calls)."""
    clean_dir, inj_dir, papers = corpus(run_dir)
    out = {}
    for tool in sorted(d for d in run_dir.glob(f"{tag}-r*") if d.is_dir()):
        n = 0
        for variant, d in (("clean", clean_dir), ("injected", inj_dir)):
            for paper in papers:
                rp = tool / "rewrites" / variant / f"{paper}.jsonl"
                rows = load(rp)
                flags, r = flags_from_rows((d / paper).read_bytes(), rows)
                n += r
                write(tool / variant / f"{paper}.jsonl", flags)
                write(rp, rows)
        out[tool.name] = {"escape_repairs": n}
    return out


# --- summary -----------------------------------------------------------------


def summary(run_dir: Path, tag: str) -> dict:
    manifest = json.loads((ROOT / "corpus" / "manifest.json").read_text())
    clean_dir, inj_dir, files = corpus(run_dir)
    words = sum(p["prose_words"] for p in manifest["papers"])
    inv = json.loads((ROOT / "corpus" / "injection-invalid.json").read_text())["items"]
    invalid = {(i["paper"], i["gold_index"]) for i in inv}
    out = {}
    for tool in sorted(d.name for d in run_dir.glob(f"{tag}-r*") if d.is_dir()):
        t = {}
        for variant, d in (("clean", clean_dir), ("injected", inj_dir)):
            changed_words = regions_n = regions_masked = pars_changed = pars_outside = pars = 0
            for f in files:
                flags = load(run_dir / tool / variant / f"{f}.jsonl")
                kept = mask_filter(flags, d / f)
                regions_n += len(flags)
                regions_masked += len(flags) - len(kept)
                changed_words += sum(max(x["old_words"], x["new_words"]) for x in flags)
                gold = []
                if variant == "injected":
                    gold = [g for k, g in enumerate(load(d / f"{f}.gold.jsonl"))
                            if (f.rsplit(".", 1)[0], k) not in invalid]
                for row in load(run_dir / tool / "rewrites" / variant / f"{f}.jsonl"):
                    pars += 1
                    if not row["changed"]:
                        continue
                    pars_changed += 1
                    s0 = row["start"]
                    e0 = s0 + len(row["original"].encode())
                    mine = [x for x in kept if s0 <= x["start"] < e0]
                    if any(not any(overlaps(x, g) for g in gold) for x in mine):
                        pars_outside += 1
            t[variant] = {
                "paragraphs": pars,
                "paragraphs_changed": pars_changed,
                "paragraphs_changed_outside_injected": pars_outside,
                "regions": regions_n,
                "regions_only_markup": regions_masked,
                "changed_words": changed_words,
                "changed_words_per_1k": round(1000 * changed_words / words, 2),
            }
        out[tool] = t
    return out


def main() -> None:
    global OPENAI, CONCURRENCY
    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    ap.add_argument("--tag", default="sg-b4")
    ap.add_argument("--repeats", type=int, default=1)
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--summary", action="store_true")
    ap.add_argument("--rediff", action="store_true", help="recompute flags from saved rewrites")
    ap.add_argument("--context", choices=["document", "paragraph"], default="document")
    ap.add_argument("--corpus", help="recorded in meta.json on first use (as run.py)")
    ap.add_argument("--backend", choices=["anthropic", "openai"], default="anthropic")
    ap.add_argument("--base-url", default="http://localhost:8080/v1", help="openai backend")
    ap.add_argument("--model", help="openai backend: model name sent to the server")
    ap.add_argument("--api-key-env", help="openai backend: env var holding a key (local servers need none)")
    ap.add_argument("--extra", default="{}", help='openai backend: JSON merged into each request, '
                    'e.g. \'{"chat_template_kwargs":{"enable_thinking":false}}\'')
    ap.add_argument("--concurrency", type=int, default=CONCURRENCY, help="requests in flight per paper")
    args = ap.parse_args()
    CONCURRENCY = args.concurrency
    if args.backend == "openai":
        if not args.model:
            sys.exit("--model is required with --backend openai")
        OPENAI = {"url": args.base_url.rstrip("/") + "/chat/completions", "model": args.model,
                  "key": os.environ.get(args.api_key_env) if args.api_key_env else None,
                  "extra": json.loads(args.extra)}
    run_dir = RUNS / args.run

    if args.rediff:
        print(json.dumps(rediff(run_dir, args.tag)))
        return

    if args.summary:
        s = summary(run_dir, args.tag)
        (run_dir / f"summary-{args.tag}.json").write_text(json.dumps(s, indent=1) + "\n")
        print(json.dumps(s, indent=1))
        return

    if OPENAI is None and not os.environ.get("ANTHROPIC_API_KEY"):
        sys.exit("ANTHROPIC_API_KEY is not set")
    meta_path = run_dir / "meta.json"
    run_dir.mkdir(parents=True, exist_ok=True)
    meta = json.loads(meta_path.read_text()) if meta_path.exists() else {"run": args.run}
    if args.corpus:
        if meta.get("corpus", args.corpus) != args.corpus:
            sys.exit(f"run {args.run} uses corpus {meta['corpus']}")
        meta["corpus"] = args.corpus
        meta_path.write_text(json.dumps(meta, indent=1) + "\n")
    clean_dir, inj_dir, papers = corpus(run_dir)
    entry = meta.setdefault("suggest_runs", {}).setdefault(args.tag, {"jobs": {}})
    backend = ({"backend": "openai", "base_url": args.base_url, "model": OPENAI["model"], "extra": OPENAI["extra"],
                "effort": None, "thinking": "via extra"} if OPENAI else
               {"backend": "anthropic", "model": MODEL, "effort": "medium", "thinking": "disabled"})
    entry.update({"commit": commit(), **backend, "batch": BATCH, "concurrency": CONCURRENCY,
                  "max_tokens": MAX_TOKENS, "context": args.context, "suggest_prompt_version": SUGGEST_PROMPT_VERSION,
                  "repeats": args.repeats})
    jobs = []
    for r in range(1, args.repeats + 1):
        tool = f"{args.tag}-r{r}"
        for paper in papers:
            for variant, d in (("clean", clean_dir), ("injected", inj_dir)):
                out = run_dir / tool / variant / f"{paper}.jsonl"
                if out.exists():
                    continue
                jobs.append((tool, variant, paper, d / paper, out,
                             run_dir / tool / "logs" / variant / f"{paper}.jsonl",
                             run_dir / tool / "rewrites" / variant / f"{paper}.jsonl"))
    with cf.ThreadPoolExecutor(args.jobs) as ex:
        futs = {ex.submit(run_paper, *j[3:], args.context): j for j in jobs}
        for fut in cf.as_completed(futs):
            tool, variant, paper, *_ = futs[fut]
            res = fut.result()
            entry["jobs"][f"{tool}/{variant}/{paper}"] = res
            print(f"{tool} {variant} {paper}: {res}", flush=True)
    entry["usage"] = usage_totals(list(run_dir.glob(f"{args.tag}-r*/logs/*/*.jsonl")))
    entry["finished"] = datetime.datetime.now().isoformat(timespec="seconds")
    meta_path.write_text(json.dumps(meta, indent=1) + "\n")
    print(json.dumps(entry["usage"]))


if __name__ == "__main__":
    main()
