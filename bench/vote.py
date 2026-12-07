#!/usr/bin/env python3
"""Simulate k-of-n voting over a tool's repeated runs.

A flag is kept if overlapping flags occur in at least k of the n runs; the
representative is the first occurrence (lowest run), as in the server's
`vote`. Flags pass the shared markup filter first. Recall leaves out
injections listed in corpus/injection-invalid.json, as score.py does.

Usage: bench/vote.py RUN TAG   (e.g. r1 fc-b4; writes runs/<run>/voting-<tag>-excl.json)
       bench/vote.py RUN TAG --write K DEST_RUN   (write the k-of-n flags as
       tool DEST_RUN/<tag>-vote<K>/{clean,injected}/, e.g. for sheet.py)
"""

import collections
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from score import corpus, load, mask_filter, overlaps  # noqa: E402

ROOT = Path(__file__).resolve().parent


def vote(lists: list[list[dict]], k: int) -> list[dict]:
    groups: list[tuple[dict, set]] = []
    for v, flags in enumerate(lists):
        for f in flags:
            for g, runs in groups:
                if overlaps(g, f):
                    runs.add(v)
                    break
            else:
                groups.append((f, {v}))
    return [g for g, runs in groups if len(runs) >= k]


def write_voted(run: Path, tag: str, k: int, dest: Path) -> None:
    reps = sorted(d for d in run.glob(f"{tag}-r*") if d.is_dir())
    clean_dir, inj_dir, files = corpus(run)
    for variant, d in (("clean", clean_dir), ("injected", inj_dir)):
        for f in files:
            flags = vote([mask_filter(load(r / variant / f"{f}.jsonl"), d / f) for r in reps], k)
            out = dest / f"{tag}-vote{k}" / variant / f"{f}.jsonl"
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text("".join(json.dumps(x) + "\n" for x in flags))


def main() -> None:
    if "--write" in sys.argv:
        i = sys.argv.index("--write")
        return write_voted(ROOT / "runs" / sys.argv[1], sys.argv[2], int(sys.argv[i + 1]), ROOT / "runs" / sys.argv[i + 2])
    run, tag = ROOT / "runs" / sys.argv[1], sys.argv[2]
    reps = sorted(d for d in run.glob(f"{tag}-r*") if d.is_dir())
    clean_dir, inj_dir, files = corpus(run)
    manifest = json.loads((ROOT / "corpus" / "manifest.json").read_text())
    words = sum(p["prose_words"] for p in manifest["papers"])
    invalid = {(i["paper"], i["gold_index"])
               for i in json.loads((ROOT / "corpus" / "injection-invalid.json").read_text())["items"]}
    out = {"runs": [r.name for r in reps]}
    for k in range(1, len(reps) + 1):
        found, total = collections.Counter(), collections.Counter()
        clean = 0
        for f in files:
            gold = [g for i, g in enumerate(load(inj_dir / f"{f}.gold.jsonl"))
                    if (f.rsplit(".", 1)[0], i) not in invalid]
            inj = vote([mask_filter(load(r / "injected" / f"{f}.jsonl"), inj_dir / f) for r in reps], k)
            clean += len(vote([mask_filter(load(r / "clean" / f"{f}.jsonl"), clean_dir / f) for r in reps], k))
            for g in gold:
                total[g["type"]] += 1
                found[g["type"]] += any(overlaps(g, x) for x in inj)
        out[str(k)] = {
            "recall": round(sum(found.values()) / sum(total.values()), 3),
            "clean_per_1k": round(1000 * clean / words, 2),
            "by_type": {t: f"{found[t]}/{n}" for t, n in sorted(total.items())},
        }
    (run / f"voting-{tag}-excl.json").write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
