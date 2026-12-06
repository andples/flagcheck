#!/usr/bin/env python3
"""Combine two flag sources from existing runs (no API calls).

A source is TAG:K (k-of-n voting over TAG-r1..rN, as vote.py) or TAG-rN (one
run). Optional category filter on B: TAG:K@agreement,grammar.

Rules:
  union      A + B (B flags overlapping an A flag are not counted twice)
  a+b-cats   A + B flags in the given categories only (same as union with @)
  both       A flags confirmed by an overlapping B flag

Usage: bench/hybrid.py RUN A B [B ...]
  e.g. bench/hybrid.py r1 sg-b4-r1 fc-b4:2@agreement fc-b4:2 fc-b4:1
Prints recall, recall by type and clean flags/1k for each A x B x rule, and
writes runs/<run>/hybrid.json.
"""

import collections
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from score import corpus, load, mask_filter, overlaps  # noqa: E402
from vote import vote  # noqa: E402

ROOT = Path(__file__).resolve().parent


def source(run: Path, spec: str, variant: str, f: str, path: Path) -> list[dict]:
    spec, _, cats = spec.partition("@")
    if ":" in spec:
        tag, k = spec.split(":")
        reps = sorted(d for d in run.glob(f"{tag}-r*") if d.is_dir())
        flags = vote([mask_filter(load(r / variant / f"{f}.jsonl"), path) for r in reps], int(k))
    else:
        flags = mask_filter(load(run / spec / variant / f"{f}.jsonl"), path)
    if cats:
        flags = [x for x in flags if x["category"] in cats.split(",")]
    return flags


def combine(a: list[dict], b: list[dict], rule: str) -> list[dict]:
    if rule == "union":
        return a + [x for x in b if not any(overlaps(x, y) for y in a)]
    return [x for x in a if any(overlaps(x, y) for y in b)]


def main() -> None:
    run, a_spec, b_specs = ROOT / "runs" / sys.argv[1], sys.argv[2], sys.argv[3:]
    clean_dir, inj_dir, files = corpus(run)
    manifest = json.loads((ROOT / "corpus" / "manifest.json").read_text())
    words = sum(p["prose_words"] for p in manifest["papers"])
    invalid = {(i["paper"], i["gold_index"])
               for i in json.loads((ROOT / "corpus" / "injection-invalid.json").read_text())["items"]}
    out = {}
    for b_spec in b_specs:
        for rule in ("union", "both"):
            found, total = collections.Counter(), collections.Counter()
            clean = 0
            for f in files:
                gold = [g for i, g in enumerate(load(inj_dir / f"{f}.gold.jsonl"))
                        if (f.rsplit(".", 1)[0], i) not in invalid]
                inj = combine(source(run, a_spec, "injected", f, inj_dir / f),
                              source(run, b_spec, "injected", f, inj_dir / f), rule)
                clean += len(combine(source(run, a_spec, "clean", f, clean_dir / f),
                                     source(run, b_spec, "clean", f, clean_dir / f), rule))
                for g in gold:
                    total[g["type"]] += 1
                    found[g["type"]] += any(overlaps(g, x) for x in inj)
            key = f"{a_spec} {rule} {b_spec}"
            out[key] = {
                "recall": round(sum(found.values()) / sum(total.values()), 3),
                "clean_per_1k": round(1000 * clean / words, 2),
                "by_type": {t: f"{found[t]}/{n}" for t, n in sorted(total.items())},
            }
            print(f"{key:45} recall {out[key]['recall']:.3f}  clean/1k {out[key]['clean_per_1k']:5}  "
                  f"agr {out[key]['by_type'].get('agreement')}")
    (run / "hybrid.json").write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    main()
