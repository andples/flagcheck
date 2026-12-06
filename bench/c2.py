#!/usr/bin/env python3
"""Build corpus C2: 40 papers in LaTeX, Markdown and Typst.

C2 = the 10 papers of the first corpus (bench/corpus/manifest.json) plus the
next papers in the same fixed hash order and under the same rules
(corpus.py), until there are 40. Markdown and Typst copies are made from
the flattened LaTeX with pandoc. A new paper is taken only if both
conversions are clean enough (see `converted`), so the three formats share
almost the same paper set; a first-corpus paper that does not convert stays
in LaTeX and is dropped from that format, with the reason in the manifest.

Injection: the LaTeX copy is injected exactly as inject.py v2 (so the 10
old papers get byte-identical injected files). The Markdown and Typst
copies carry the same errors (same word, same change): the injected LaTeX
is converted too, its differences from the converted clean LaTeX locate
each error, and the injected copy is then built by applying only those
changes to the converted clean text. An error is kept in a format only if
its word is unmasked prose there too (flagcheck segment). Every gold line
has `latex_index`, its index in the paper's LaTeX gold.

Usage:
  bench/c2.py select [--n 40]   downloads (arXiv, 3 s apart) + manifest
  bench/c2.py build             converts, injects, writes gold, verifies

Output: bench/data/c2/<latex|markdown|typst>/<clean|injected>/, manifest
bench/corpus/c2/manifest.json. Needs pandoc (PANDOC or ~/.local/opt) and
`cargo build --release`.
"""

import argparse
import difflib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import corpus as c1  # noqa: E402
import inject as inj  # noqa: E402

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data" / "c2"
C1_MANIFEST = ROOT / "corpus" / "manifest.json"
MANIFEST = ROOT / "corpus" / "c2" / "manifest.json"
PANDOC = Path(os.environ.get("PANDOC", Path.home() / ".local/opt/pandoc-3.14/bin/pandoc"))
ABSTRACT = ROOT / "c2-abstract.lua"
FORMATS = {"latex": ".tex", "markdown": ".md", "typst": ".typ"}
# A conversion is clean enough when pandoc succeeds and the converted
# prose word count is within this ratio of the LaTeX one.
RATIO = (0.8, 1.2)
WORD = re.compile(rb"[A-Za-z]+(?:'[a-z]+)?")


def pandoc_version() -> str:
    return subprocess.run([PANDOC, "--version"], capture_output=True, text=True, check=True).stdout.split("\n")[0]


def pandoc(src: Path, fmt: str) -> bytes:
    """Convert flattened LaTeX, keeping the abstract (c2-abstract.lua).
    Runs in an empty directory so pandoc does not parse the paper's local
    .sty files."""
    with tempfile.TemporaryDirectory() as cwd:
        p = subprocess.run(
            [PANDOC, "-f", "latex", "-t", fmt, "--wrap=preserve", "-L", str(ABSTRACT), str(src.resolve())],
            capture_output=True, cwd=cwd, timeout=180,
        )
    if p.returncode != 0:
        err = p.stderr.decode(errors="replace").replace(str(src.resolve()), src.name).strip().splitlines()
        raise ValueError(f"{fmt}: pandoc exit {p.returncode}: {' '.join(err[:2])[:100]}")
    return p.stdout


def converted(tex: Path, latex_words: int, fmt: str, out: Path) -> dict:
    """Convert, write `out`, return {file, prose_words} or raise ValueError."""
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(pandoc(tex, fmt))
    words = c1.prose_words(out)
    r = words / latex_words
    if not RATIO[0] <= r <= RATIO[1]:
        out.unlink()
        raise ValueError(f"{fmt}: {words} prose words vs {latex_words} in LaTeX (ratio {r:.2f})")
    return {"file": out.name, "prose_words": words}


def load() -> dict:
    if MANIFEST.exists():
        return json.loads(MANIFEST.read_text())
    old = json.loads(C1_MANIFEST.read_text())
    papers = []
    for p in old["papers"]:
        src = ROOT / "data" / "papers" / p["file"]
        dst = DATA / "latex" / "clean" / p["file"]
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
        assert hashlib.sha256(dst.read_bytes()).hexdigest() == p["sha256"], p["id"]
        papers.append({**p, "from": "c1"})
    return {
        "corpus": "c2",
        "rules": "corpus.py rules (see RECORD.md section 2); new papers must also convert to Markdown and "
        f"Typst with pandoc, prose words within {RATIO[0]}-{RATIO[1]} of the LaTeX count",
        "listing": "OAI-PMH set cs, 2026-10-01..2026-10-02 (same as c1), sha256(id) order",
        "pandoc": pandoc_version(),
        "papers": papers,
        "rejected": dict(old["rejected"]),
    }


def save(m: dict) -> None:
    MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST.write_text(json.dumps(m, indent=1) + "\n")


def formats_for(p: dict) -> dict:
    """Convert one paper's clean LaTeX to Markdown and Typst."""
    tex = DATA / "latex" / "clean" / p["file"]
    out = {"latex": {"file": p["file"], "prose_words": p["prose_words"]}}
    for fmt in ("markdown", "typst"):
        dst = DATA / fmt / "clean" / p["file"].replace(".tex", FORMATS[fmt])
        try:
            out[fmt] = converted(tex, p["prose_words"], fmt, dst)
        except (ValueError, subprocess.TimeoutExpired) as e:
            out[fmt] = {"dropped": str(e)[:160]}
    return out


def select(n: int) -> None:
    m = load()
    for p in m["papers"]:
        if "formats" not in p:
            p["formats"] = formats_for(p)
            print(f"c1   {p['id']}: " + ", ".join(f"{k} {v.get('prose_words', 'dropped')}" for k, v in p["formats"].items()), file=sys.stderr)
    save(m)
    have = {p["id"] for p in m["papers"]}
    pool = [p for p in c1.listing("2026-10-01", "2026-10-02") if c1.eligible(p)]
    pool.sort(key=lambda p: hashlib.sha256(p["id"].encode()).hexdigest())
    for p in pool:
        if len(m["papers"]) >= n:
            break
        pid = p["id"]
        if pid in have or pid in m["rejected"]:
            continue
        name = pid.replace("/", "_")
        try:
            src = DATA / "src" / name
            if not (src.is_dir() and any(src.iterdir())):  # reuse an earlier download
                body, ctype = c1.get(f"https://arxiv.org/e-print/{pid}v1")
                c1.unpack(body, ctype, src)
            flat = c1.flatten(c1.find_main(src), src.resolve())
            out = DATA / "latex" / "clean" / f"{name}.tex"
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(flat)
            words = c1.prose_words(out)
            if not c1.MIN_WORDS <= words <= c1.MAX_WORDS:
                raise ValueError(f"{words} prose words")
            entry = {
                "id": pid,
                "version": 1,
                "title": p["title"],
                "first_submitted": c1.first_month(pid),
                "categories": p["categories"],
                "license": c1.LICENCES[p["license"]],
                "file": out.name,
                "sha256": hashlib.sha256(out.read_bytes()).hexdigest(),
                "prose_words": words,
                "from": "c2",
            }
            entry["formats"] = formats_for(entry)
            bad = [v["dropped"] for v in entry["formats"].values() if "dropped" in v]
            if bad:
                raise ValueError("; ".join(bad))
        except Exception as e:  # noqa: BLE001 - record and move on
            m["rejected"][pid] = str(e)[:160]
            print(f"skip {pid}: {e}", file=sys.stderr)
            save(m)
            continue
        m["papers"].append(entry)
        print(f"ok   {pid}: {words} words, {entry['license']}", file=sys.stderr)
        save(m)
    save(m)


# --- build -------------------------------------------------------------------


def words(b: bytes) -> list[tuple[int, int, bytes]]:
    return [(x.start(), x.end(), x.group()) for x in WORD.finditer(b)]


def context(text: bytes, s: int, e: int, span: int = 200) -> set[bytes]:
    return {w.lower() for w in re.findall(rb"[A-Za-z]{4,}", text[max(0, s - span) : s] + b" " + text[e : e + span])}


def same_place(latex: bytes, ls: int, le: int, text: bytes, s: int, e: int) -> bool:
    """Most words near the converted site also occur near the LaTeX site."""
    a, b = context(latex, ls, le), context(text, s, e)
    return bool(b) and len(a & b) >= 0.5 * len(b)


def locate(clean: bytes, injected: bytes, gold: list[dict], latex: bytes) -> tuple[list[dict], int]:
    """Find each LaTeX gold error in converted text. Returns candidate sites
    {start, end (in `clean`), type, original, injected, latex_index} and the
    number of differences that matched no gold error. `gold` items carry
    clean_start/clean_end, their place in the clean LaTeX `latex`."""
    tc, ti = words(clean), words(injected)
    sm = difflib.SequenceMatcher(None, [w for *_, w in tc], [w for *_, w in ti], autojunk=False)
    cands = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "replace" and i2 - i1 == 1 and j2 - j1 == 1:
            s, e, w = tc[i1]
            cands.append((s, e, w.decode(), ti[j1][2].decode()))
        elif tag == "insert" and j2 - j1 == 1:
            w = ti[j1][2]
            for i in (i1 - 1, i1):
                if 0 <= i < len(tc) and tc[i][2] == w:
                    cands.append((tc[i][0], tc[i][1], w.decode(), f"{w.decode()} {w.decode()}"))
                    break
            else:
                cands.append(None)
        elif tag != "equal":
            cands.append(None)
    # Pair differences with gold errors by a common subsequence of
    # (original, injected), so text that pandoc drops, moves or repeats costs
    # only the errors in it. A pair is kept only if the surrounding words
    # agree (see `same_place`).
    stray = sum(1 for x in cands if x is None)
    cands = [x for x in cands if x is not None]
    sm2 = difflib.SequenceMatcher(None, [(c[2], c[3]) for c in cands],
                                  [(g["original"], g["injected"]) for g in gold], autojunk=False)
    sites = []
    for a, b, size in sm2.get_matching_blocks():
        for d in range(size):
            s, e, orig, new = cands[a + d]
            g = gold[b + d]
            if same_place(latex, g["clean_start"], g["clean_end"], clean, s, e):
                sites.append({"start": s, "end": e, "type": g["type"], "original": orig, "injected": new,
                              "latex_index": b + d})
    stray += len(cands) - len(sites)
    return sites, stray


def apply(clean: bytes, sites: list[dict]) -> tuple[bytes, list[dict]]:
    out, gold, pos = bytearray(), [], 0
    for s in sorted(sites, key=lambda x: x["start"]):
        out += clean[pos : s["start"]]
        a = len(out)
        out += s["injected"].encode()
        gold.append({"start": a, "end": len(out), "type": s["type"], "original": s["original"],
                     "injected": s["injected"], "latex_index": s["latex_index"]})
        pos = s["end"]
    out += clean[pos:]
    return bytes(out), gold


def unmasked(path: Path, spans: list[tuple[int, int]]) -> list[bool]:
    seg = json.loads(subprocess.run([c1.FLAGCHECK, "segment", path], capture_output=True, check=True).stdout)
    n = path.stat().st_size
    masked = bytearray(n)
    for s, e in seg["mask"]:
        masked[s:e] = b"\x01" * (e - s)
    inpar = bytearray(n)
    for s, e in seg["paragraphs"]:
        inpar[s:e] = b"\x01" * (e - s)
    return [all(inpar[s:e]) and not any(masked[s:e]) for s, e in spans]


def verify(clean: bytes, text: bytes, gold: list[dict]) -> None:
    rebuilt, pos = bytearray(), 0
    for g in gold:
        assert text[g["start"] : g["end"]] == g["injected"].encode(), g
        rebuilt += text[pos : g["start"]] + g["original"].encode()
        pos = g["end"]
    rebuilt += text[pos:]
    assert bytes(rebuilt) == clean, "gold does not invert to the clean text"


def write_gold(path: Path, gold: list[dict]) -> None:
    path.write_text("".join(json.dumps(g) + "\n" for g in gold))


def build() -> None:
    m = json.loads(MANIFEST.read_text())
    dic = inj.dictionary()
    total = {f: 0 for f in FORMATS}
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        for p in m["papers"]:
            tex = DATA / "latex" / "clean" / p["file"]
            assert hashlib.sha256(tex.read_bytes()).hexdigest() == p["sha256"], p["id"]
            text, gold = inj.inject(tex, p["id"], dic)
            gold = [{**g, "latex_index": k} for k, g in enumerate(gold)]
            verify(tex.read_bytes(), text, gold)
            d = DATA / "latex" / "injected"
            d.mkdir(parents=True, exist_ok=True)
            (d / p["file"]).write_bytes(text)
            write_gold(d / (p["file"] + ".gold.jsonl"), gold)
            p["formats"]["latex"]["injected"] = len(gold)
            if p["from"] == "c1":
                old = ROOT / "data" / "injected" / p["file"]
                p["formats"]["latex"]["same_as_c1_injected"] = old.read_bytes() == text
            total["latex"] += len(gold)
            gold_clean, delta = [], 0
            for g in gold:
                a = g["start"] - delta
                gold_clean.append({**g, "clean_start": a, "clean_end": a + len(g["original"].encode())})
                delta += len(g["injected"].encode()) - len(g["original"].encode())
            line = [f"latex {len(gold)}"]
            for fmt in ("markdown", "typst"):
                info = p["formats"][fmt]
                if "file" not in info:
                    continue
                clean_path = DATA / fmt / "clean" / info["file"]
                clean = clean_path.read_bytes()
                tmp_tex = tmp / p["file"]
                tmp_tex.write_bytes(text)
                conv = pandoc(tmp_tex, fmt)
                sites, stray = locate(clean, conv, gold_clean, tex.read_bytes())
                ok = unmasked(clean_path, [(s["start"], s["end"]) for s in sites])
                masked_out = sum(1 for x in ok if not x)
                sites = [s for s, x in zip(sites, ok) if x]
                out_path = DATA / fmt / "injected" / info["file"]
                out_path.parent.mkdir(parents=True, exist_ok=True)
                # The change itself can move the mask (rare); drop such sites.
                while True:
                    itext, igold = apply(clean, sites)
                    out_path.write_bytes(itext)
                    ok = unmasked(out_path, [(g["start"], g["end"]) for g in igold])
                    if all(ok):
                        break
                    bad = {g["latex_index"] for g, x in zip(igold, ok) if not x}
                    masked_out += len(bad)
                    sites = [s for s in sites if s["latex_index"] not in bad]
                verify(clean, itext, igold)
                write_gold(out_path.parent / (info["file"] + ".gold.jsonl"), igold)
                info.update({"injected": len(igold), "not_found": len(gold) - len(igold) - masked_out,
                             "masked": masked_out, "stray_diffs": stray})
                total[fmt] += len(igold)
                line.append(f"{fmt} {len(igold)}")
            print(f"{p['id']}: " + ", ".join(line))
    m["pandoc"] = pandoc_version()
    m["totals"] = {
        f: {
            "papers": sum(1 for p in m["papers"] if "file" in p["formats"][f]),
            "prose_words": sum(p["formats"][f].get("prose_words", 0) for p in m["papers"] if "file" in p["formats"][f]),
            "injected": total[f],
        }
        for f in FORMATS
    }
    save(m)
    print(json.dumps(m["totals"]))


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("select")
    s.add_argument("--n", type=int, default=40)
    sub.add_parser("build")
    args = ap.parse_args()
    if not c1.FLAGCHECK.exists():
        sys.exit("build first: cargo build --release")
    if args.cmd == "select":
        select(args.n)
    else:
        build()


if __name__ == "__main__":
    main()
