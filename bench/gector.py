#!/usr/bin/env python3
"""B2: GECToR baseline, a non-LLM neural grammatical error corrector.

Runs gotutiyan/gector (unofficial PyTorch GECToR, pretrained English
weights from Hugging Face) locally over the same paragraphs flagcheck and
suggest.py check (`flagcheck segment` byte ranges), as raw source exactly
as the LLM sees it: markup is not removed.

Each paragraph is split into sentences (after . ! ? and whitespace), each
sentence into tokens the way GEC training data is tokenized (punctuation
and clitics split off), and a sentence longer than the model's 80-subword
window is cut into chunks so nothing is silently truncated. GECToR's
corrections are diffed against the input tokens with suggest.py's
`regions`; every changed region becomes a flag on the original span.

Configs:
  default  the implementation's defaults: keep_confidence 0,
           min_error_prob 0, 5 iterations
  bea      the inference thresholds the implementation's author tuned on
           BEA-2019 dev for this checkpoint (README; roberta-large-5k:
           keep_confidence 0.0, min_error_prob 0.6). Not tuned on our data.

Writes bench/runs/<run>/gector-<model>[-bea]/{clean,injected}/<paper>.jsonl
(flags), .../rewrites/<variant>/<paper>.jsonl (input and output tokens per
chunk), and meta.json["gector_runs"] (read-modify-write once, at the end).

Needs the venv in ~/.local/opt/gector-env (torch, transformers, gector):
  ~/.local/opt/gector-env/bin/python -I bench/gector.py RUN [--config default|bea]
No network: the model directory and roberta-large config/tokenizer files are
local (HF_HUB_OFFLINE is set).
"""

import argparse
import datetime
import io
import json
import os
import re
import subprocess
import sys
import time
from contextlib import redirect_stdout
from pathlib import Path

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run import FLAGCHECK, commit, write  # noqa: E402
from score import corpus  # noqa: E402
from suggest import regions  # noqa: E402

ROOT = Path(__file__).resolve().parent
RUNS = ROOT / "runs"
OPT = Path.home() / ".local/opt"
MODELS = OPT / "gector-models"
SRC = OPT / "gector-src/repo"

# Model -> (Hugging Face id, revision, base encoder dir, published BEA-dev thresholds)
KNOWN = {
    "roberta-large-5k": ("gotutiyan/gector-roberta-large-5k", "21257faa75501dc12291ee3614bf568a73d0450e",
                         "roberta-large", {"keep_confidence": 0.0, "min_error_prob": 0.6}),
}
CONFIGS = {"default": {"keep_confidence": 0.0, "min_error_prob": 0.0}}
N_ITERATION = 5
BATCH = 64

# Sentence end: . ! ? then whitespace, unless the next word starts in lower
# case or the dot ends a common abbreviation.
SENT = re.compile(r"(?<=[.!?])\s+(?=\S)")
ABBREV = re.compile(r"(?:\b(?:e\.g|i\.e|et al|etc|vs|cf|Fig|Figs|Eq|Eqs|Sec|Tab|resp|approx|No|Dr|Mr|Ms|Prof)\.)$")


def sentences(text: str) -> list[str]:
    out, last = [], 0
    for m in SENT.finditer(text):
        nxt = text[m.end()]
        if nxt.islower() or ABBREV.search(text[last:m.start()]):
            continue
        out.append(text[last:m.start()])
        last = m.end()
    out.append(text[last:])
    return out
# GEC-style tokens: clitics and punctuation split off, hyphenated words kept.
TOK = re.compile(r"[nN][’']t\b|[’'](?:s|re|ve|ll|d|m|S|RE|VE|LL|D|M)\b|\w+?(?=[nN][’']t\b)|\w+(?:-\w+)*|[^\w\s]")


_PKG = None


def _pkg():
    """The installed `gector` package. This file has the same name and its
    directory comes first on sys.path, so import with bench/ hidden."""
    import importlib

    global _PKG
    if _PKG is not None:
        return _PKG

    saved, mine = sys.path[:], sys.modules.pop("gector", None)
    sys.path[:] = [p for p in sys.path if Path(p or ".").resolve() != ROOT]
    try:
        pkg = importlib.import_module("gector")
        importlib.import_module("gector.configuration")
        importlib.import_module("gector.modeling")
    finally:
        sys.path[:] = saved
    if mine is not None:
        sys.modules["gector"] = mine
    _PKG = pkg
    return pkg


def load(model: str):
    import torch
    from transformers import AutoConfig, AutoModel, AutoTokenizer

    pkg = _pkg()
    GECToR, load_verb_dict, modeling = pkg.GECToR, pkg.load_verb_dict, pkg.modeling
    GECToRConfig = pkg.configuration.GECToRConfig

    hf_id, rev, base, _ = KNOWN[model]
    mdir = MODELS / f"gector-{model}"
    cfg = GECToRConfig.from_pretrained(mdir)
    cfg.model_id = str(MODELS / base)
    # transformers 5 drops max_length (a generation setting) from configs;
    # the implementation reads it as the subword window. Restore it.
    cfg.max_length = json.loads((mdir / "config.json").read_text())["max_length"]

    # GECToR.__init__ downloads the base encoder's pretrained weights, which
    # the checkpoint then overwrites. Build the encoder from its config only.
    class _Auto:
        @staticmethod
        def from_pretrained(mid, **kw):
            return AutoModel.from_config(AutoConfig.from_pretrained(mid), **kw)

    modeling.AutoModel = _Auto
    m, info = GECToR.from_pretrained(mdir, config=cfg, output_loading_info=True)
    bad = {k: v for k, v in info.items() if v and k in ("missing_keys", "unexpected_keys", "mismatched_keys")}
    if bad:
        sys.exit(f"checkpoint did not load cleanly: {bad}")
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    m = m.eval().to(dev)
    tok = AutoTokenizer.from_pretrained(mdir)
    enc, dec = load_verb_dict(str(MODELS / "verb-form-vocab.txt"))
    return m, tok, enc, dec, dev


def chunks(text: str, sub_len, limit: int) -> list[list[tuple[int, int, str]]]:
    """Sentences of `text` as token lists (char start, end, token), each cut
    to at most `limit` subwords."""
    out = []
    pos = 0
    for sent in sentences(text):
        base = text.index(sent, pos)
        pos = base + len(sent)
        toks = [(base + m.start(), base + m.end(), m.group()) for m in TOK.finditer(sent)]
        cur, n = [], 0
        for t in toks:
            k = sub_len(t[2])
            if cur and n + k > limit:
                out.append(cur)
                cur, n = [], 0
            cur.append(t)
            n += k
        if cur:
            out.append(cur)
    return out


def run_variant(src: Path, out: Path, rew: Path, model, tok, enc, dec, params: dict, cache: dict) -> dict:
    predict = _pkg().predict

    t0 = time.time()
    raw = src.read_bytes()
    seg = json.loads(subprocess.run([FLAGCHECK, "segment", src], capture_output=True, check=True).stdout)

    def sub_len(w: str) -> int:
        if w not in cache:
            cache[w] = len(tok([w], is_split_into_words=True, add_special_tokens=False)["input_ids"])
        return cache[w]

    # $START plus <s> and </s> take three of the model's positions.
    limit = model.config.max_length - 3
    items = []  # (paragraph start byte, paragraph text, token list)
    for s, e in seg["paragraphs"]:
        ptext = raw[s:e].decode()
        for c in chunks(ptext, sub_len, limit):
            items.append((s, ptext, c))
    srcs = [" ".join(t[2] for t in c) for _, _, c in items]
    with redirect_stdout(io.StringIO()):
        outs = predict(model, tok, srcs, enc, dec, n_iteration=N_ITERATION, batch_size=BATCH, **params) if srcs else []

    flags, rows = [], []
    for (pstart, ptext, c), joined, new in zip(items, srcs, outs):
        starts = {}
        p = 0
        for i, t in enumerate(c):
            starts[p] = i
            p += len(t[2]) + 1
        ends = {s + len(c[i][2]): i for s, i in starts.items()}
        rs = regions(joined, new)
        if rs:
            rows.append({"start": pstart + len(ptext[: c[0][0]].encode()), "input": joined, "output": new})
        for r in rs:
            a, b = c[starts[r["start"]]], c[ends[r["end"]]]
            fs = pstart + len(ptext[: a[0]].encode())
            fe = pstart + len(ptext[: b[1]].encode())
            flags.append({"start": fs, "end": fe, "quote": raw[fs:fe].decode(), "category": f"gector-{r['op']}",
                          "old_words": r["old"], "new_words": r["new"], "to": r["to"]})
    flags.sort(key=lambda f: f["start"])
    write(out, flags)
    write(rew, rows)
    return {"seconds": round(time.time() - t0, 1), "flags": len(flags), "chunks": len(items),
            "chunks_changed": len(rows)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    ap.add_argument("--model", default="roberta-large-5k", choices=list(KNOWN))
    ap.add_argument("--config", default="default", choices=["default", "bea"])
    args = ap.parse_args()

    run_dir = RUNS / args.run
    clean_dir, inj_dir, papers = corpus(run_dir)
    params = CONFIGS["default"] if args.config == "default" else KNOWN[args.model][3]
    tool = f"gector-{args.model}" + ("" if args.config == "default" else f"-{args.config}")
    model, tok, enc, dec, dev = load(args.model)
    cache: dict = {}
    jobs = {}
    t0 = time.time()
    for paper in papers:
        for variant, d in (("clean", clean_dir), ("injected", inj_dir)):
            res = run_variant(d / paper, run_dir / tool / variant / f"{paper}.jsonl",
                              run_dir / tool / "rewrites" / variant / f"{paper}.jsonl",
                              model, tok, enc, dec, params, cache)
            jobs[f"{variant}/{paper}"] = res
            print(f"{tool} {variant} {paper}: {res}", flush=True)

    import torch
    import transformers

    hf_id, rev, base, _ = KNOWN[args.model]
    src_rev = subprocess.run(["git", "-C", SRC, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    base_rev = (MODELS / base / "REVISION").read_text().strip() if (MODELS / base / "REVISION").exists() else None
    entry = {
        "commit": commit(),
        "finished": datetime.datetime.now().isoformat(timespec="seconds"),
        "implementation": f"gotutiyan/gector {src_rev}",
        "model": hf_id,
        "revision": rev,
        "base_encoder": f"FacebookAI/{base} {base_rev} (config and tokenizer only; weights from the checkpoint)",
        "config": args.config,
        "n_iteration": N_ITERATION,
        **params,
        "batch_size": BATCH,
        "max_length_subwords": model.config.max_length,
        "input": "raw paragraph source (flagcheck segment), sentence split, GEC-tokenized, chunked to the window",
        "device": dev,
        "torch": torch.__version__,
        "transformers": transformers.__version__,
        "seconds": round(time.time() - t0, 1),
        "jobs": jobs,
    }
    # Other processes may write meta.json: read-modify-write once, at the end.
    meta_path = run_dir / "meta.json"
    meta = json.loads(meta_path.read_text())
    meta.setdefault("gector_runs", {})[tool] = entry
    meta_path.write_text(json.dumps(meta, indent=1) + "\n")


if __name__ == "__main__":
    main()
