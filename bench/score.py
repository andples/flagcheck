#!/usr/bin/env python3
"""Score a run.

E2 (recall on injected errors): an injected error counts as found when any
flag overlaps its byte range. Reported overall and by error type.

E1 (clean papers): flags per 1,000 prose words, before and after the shared
markup filter (a flag is removed when every letter or digit in it is inside
flagcheck's mask). Precision on clean text needs labels: see sheet.py.

Variance: for repeated flagcheck runs, recall per run and the overlap of
flag sets between runs (Jaccard over spans, matched by overlap).

Usage: bench/score.py RUN_NAME   (writes bench/runs/<run>/scores.json)
"""

import collections
import json
import re
import statistics
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
FLAGCHECK = ROOT.parent / "target" / "release" / "flagcheck"

# Corpus name -> (clean dir, injected dir, file extension). A run records
# its corpus in meta.json; older runs without one used "latex". The c2-*
# corpora (bench/c2.py) have their own manifest, with per-format files and
# prose word counts; a paper missing from a format is left out.
CORPORA = {
    "latex": ("papers", "injected", ".tex"),
    "invented": ("invented/clean", "invented/injected", ".glyph"),
    "c2-latex": ("c2/latex/clean", "c2/latex/injected", ".tex"),
    "c2-markdown": ("c2/markdown/clean", "c2/markdown/injected", ".md"),
    "c2-typst": ("c2/typst/clean", "c2/typst/injected", ".typ"),
    # W&I+LOCNESS dev (bench/wi.py): real learner errors; "clean" is the
    # corrected essay. Licence: never commit data/wi or runs on it.
    "wi": ("wi/clean", "wi/original", ".txt"),
    "wi-packed": ("wi-packed/clean", "wi-packed/original", ".txt"),
}


def corpus_name(run: Path) -> str:
    meta = run / "meta.json"
    return json.loads(meta.read_text()).get("corpus", "latex") if meta.exists() else "latex"


def corpus_papers(name: str) -> list[dict]:
    """Manifest entries with `file` and `prose_words` for this corpus."""
    if name.startswith("c2-"):
        fmt = name.removeprefix("c2-")
        manifest = json.loads((ROOT / "corpus" / "c2" / "manifest.json").read_text())
        return [
            {**p, "file": p["formats"][fmt]["file"], "prose_words": p["formats"][fmt]["prose_words"]}
            for p in manifest["papers"]
            if "file" in p["formats"][fmt]
        ]
    if name == "wi-packed":
        idx = json.loads((ROOT / "corpus" / "wi" / "packed.json").read_text())["levels"]
        return [{"file": f"{k}.txt", "prose_words": v["prose_words"]} for k, v in idx.items()]
    if name == "wi":
        return json.loads((ROOT / "corpus" / "wi" / "manifest.json").read_text())["papers"]
    ext = CORPORA[name][2]
    manifest = json.loads((ROOT / "corpus" / "manifest.json").read_text())
    return [{**p, "file": p["file"].replace(".tex", ext)} for p in manifest["papers"]]


def corpus(run: Path) -> tuple[Path, Path, list[str]]:
    name = corpus_name(run)
    c, i, _ = CORPORA[name]
    return DATA / c, DATA / i, [p["file"] for p in corpus_papers(name)]


def load(path: Path) -> list[dict]:
    return [json.loads(l) for l in path.read_text().splitlines()] if path.exists() else []


def overlaps(a: dict, b: dict) -> bool:
    return a["start"] < b["end"] and b["start"] < a["end"]


_masks: dict[Path, bytearray] = {}


def masked(path: Path) -> bytearray:
    if path not in _masks:
        seg = json.loads(subprocess.run([FLAGCHECK, "segment", path], capture_output=True, check=True).stdout)
        m = bytearray(path.stat().st_size)
        for s, e in seg["mask"]:
            m[s:e] = b"\x01" * (e - s)
        _masks[path] = m
    return _masks[path]


def mask_filter(flags: list[dict], path: Path) -> list[dict]:
    data, m = path.read_bytes(), masked(path)
    out = []
    for f in flags:
        idx = [i for i in range(f["start"], min(f["end"], len(data))) if chr(data[i]).isalnum()]
        if idx and all(m[i] for i in idx):
            continue
        out.append(f)
    return out


def jaccard(a: list[dict], b: list[dict]) -> float:
    if not a and not b:
        return 1.0
    matched = sum(1 for f in a if any(overlaps(f, g) for g in b))
    return matched / (len(a) + len(b) - matched)


def main() -> None:
    run = ROOT / "runs" / sys.argv[1]
    clean_dir, inj_dir, _ = corpus(run)
    name = corpus_name(run)
    papers = corpus_papers(name)
    words = sum(p["prose_words"] for p in papers)
    tools = sorted(d.name for d in run.iterdir() if (d / "clean").is_dir() or (d / "injected").is_dir())
    # Injections judged still-correct English are left out of recall
    # (corpus/injection-invalid.json; same gold order in every corpus copy).
    # C2 has its own list, keyed by each gold line's latex_index.
    inv_path = ROOT / "corpus" / ("c2/injection-invalid.json" if name.startswith("c2-") else "injection-invalid.json")
    invalid = {(i["paper"], i["gold_index"]) for i in json.loads(inv_path.read_text())["items"]} if inv_path.exists() and not name.startswith("wi") else set()
    gold = {
        p["file"]: [
            g
            for k, g in enumerate(load(inj_dir / (p["file"] + ".gold.jsonl")))
            if (p["file"].rsplit(".", 1)[0], g.get("latex_index", k)) not in invalid
        ]
        for p in papers
    }
    n_gold = sum(len(g) for g in gold.values())

    scores: dict = {"run": run.name, "papers": len(papers), "prose_words": words, "injected": n_gold,
                    "excluded_invalid": sum(len(load(inj_dir / (p["file"] + ".gold.jsonl"))) for p in papers) - n_gold,
                    "tools": {}}
    for tool in tools:
        t: dict = {}
        for filt in ("raw", "masked"):
            found = collections.Counter()
            by_type = collections.Counter(g["type"] for gs in gold.values() for g in gs)
            clean_flags = 0
            inj_other = 0
            for p in papers:
                f = p["file"]
                clean = load(run / tool / "clean" / f"{f}.jsonl")
                inj = load(run / tool / "injected" / f"{f}.jsonl")
                if filt == "masked":
                    clean = mask_filter(clean, clean_dir / f)
                    inj = mask_filter(inj, inj_dir / f)
                clean_flags += len(clean)
                for g in gold[f]:
                    if any(overlaps(g, x) for x in inj):
                        found[g["type"]] += 1
                inj_other += sum(1 for x in inj if not any(overlaps(x, g) for g in gold[f]))
            has_clean = (run / tool / "clean").is_dir()
            t[filt] = {
                "recall": round(sum(found.values()) / n_gold, 3),
                "recall_by_type": {k: f"{found[k]}/{v}" for k, v in sorted(by_type.items())},
                "clean_flags": clean_flags if has_clean else None,
                "clean_flags_per_1k_words": round(1000 * clean_flags / words, 2) if has_clean else None,
                "injected_other_flags": inj_other,
            }
        scores["tools"][tool] = t

    groups = collections.defaultdict(list)
    for t in tools:
        m = re.fullmatch(r"(.+)-r\d+", t)
        if m:
            groups[m.group(1)].append(t)
    scores["variance"] = {}
    for tag, reps in groups.items():
        if len(reps) < 2:
            continue
        rec = [scores["tools"][t]["masked"]["recall"] for t in reps]
        jac = []
        for i in range(len(reps)):
            for j in range(i + 1, len(reps)):
                for p in papers:
                    a = load(run / reps[i] / "clean" / f"{p['file']}.jsonl")
                    b = load(run / reps[j] / "clean" / f"{p['file']}.jsonl")
                    jac.append(jaccard(a, b))
        scores["variance"][tag] = {
            "recall_mean": round(statistics.mean(rec), 3),
            "recall_min": min(rec),
            "recall_max": max(rec),
            "clean_jaccard_mean": round(statistics.mean(jac), 3),
        }

    (run / "scores.json").write_text(json.dumps(scores, indent=1) + "\n")
    w = max(len(t) for t in tools)
    print(f"{'tool':{w}}  filter  recall  clean/1k  inj-other")
    for tool in tools:
        for filt in ("raw", "masked"):
            s = scores["tools"][tool][filt]
            c = s["clean_flags_per_1k_words"]
            print(f"{tool:{w}}  {filt:6}  {s['recall']:.3f}  {'-' if c is None else c:>8}  {s['injected_other_flags']:9}")
    for tag, v in scores["variance"].items():
        print(f"{tag} variance:", v)


if __name__ == "__main__":
    main()
