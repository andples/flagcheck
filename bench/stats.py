#!/usr/bin/env python3
"""Uncertainty and paired tests for a scored run (no API calls).

Per tool (masked flags, as score.py):
  recall with a 95 % Wilson interval (over gold errors),
  clean flags per 1k words with a 95 % bootstrap interval (resampling
  papers, 10,000 draws, seed 0).
Per pair of tools (A vs B, both scored on the same gold errors):
  McNemar exact test on found/missed per gold error (two-sided binomial on
  the discordant pairs),
  paired bootstrap interval for the difference in clean flags per 1k
  (resampling papers).
Output-format reliability, from the raw logs:
  flag-only: share of returned quotes dropped and why (quote not found =
  the model quoted text that is not in the paragraph);
  rewrite: requests with errors / unparsable replies, paragraphs missing
  from replies, escape repairs.

Usage: bench/stats.py RUN [--pairs A:B,C:D] [--tools T1,T2]
Writes runs/<run>/stats.json.
"""

import argparse
import collections
import json
import math
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from score import corpus, corpus_name, corpus_papers, load, mask_filter, overlaps  # noqa: E402

ROOT = Path(__file__).resolve().parent
DRAWS = 10_000


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (round((c - h) / d, 3), round((c + h) / d, 3))


def binom_two_sided(b: int, c: int) -> float:
    """Exact McNemar: P(X <= min(b,c)) * 2 for X ~ Bin(b+c, 0.5), capped at 1."""
    n, k = b + c, min(b, c)
    if n == 0:
        return 1.0
    p = sum(math.comb(n, i) for i in range(k + 1)) / 2**n
    return min(1.0, 2 * p)


def boot(values: list[float], weights: list[float], rng: random.Random) -> tuple[float, float]:
    """95 % interval of sum(values)/sum(weights)*1000 resampling items."""
    n = len(values)
    out = []
    for _ in range(DRAWS):
        idx = [rng.randrange(n) for _ in range(n)]
        w = sum(weights[i] for i in idx)
        out.append(1000 * sum(values[i] for i in idx) / w if w else 0.0)
    out.sort()
    return (round(out[int(0.025 * DRAWS)], 2), round(out[int(0.975 * DRAWS)], 2))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    ap.add_argument("--pairs", default="", help="comma-separated A:B tool pairs")
    ap.add_argument("--tools", default="", help="comma-separated tools (default: all)")
    args = ap.parse_args()
    run = ROOT / "runs" / args.run
    clean_dir, inj_dir, files = corpus(run)
    name = corpus_name(run)
    words = {p["file"]: p["prose_words"] for p in corpus_papers(name)}
    inv_path = ROOT / "corpus" / ("c2/injection-invalid.json" if name.startswith("c2-") else "injection-invalid.json")
    invalid = ({(i["paper"], i["gold_index"]) for i in json.loads(inv_path.read_text())["items"]}
               if inv_path.exists() and not name.startswith("wi") else set())
    gold = {f: [g for k, g in enumerate(load(inj_dir / f"{f}.gold.jsonl"))
                if (f.rsplit(".", 1)[0], g.get("latex_index", k)) not in invalid] for f in files}
    n_gold = sum(len(v) for v in gold.values())
    tools = args.tools.split(",") if args.tools else sorted(
        d.name for d in run.iterdir() if (d / "clean").is_dir() and (d / "injected").is_dir())

    found: dict[str, list[bool]] = {}
    clean_counts: dict[str, list[int]] = {}
    out: dict = {"run": args.run, "gold": n_gold, "tools": {}, "pairs": {}, "reliability": {}}
    for t in tools:
        hits, counts = [], []
        for f in files:
            inj = mask_filter(load(run / t / "injected" / f"{f}.jsonl"), inj_dir / f)
            hits += [any(overlaps(g, x) for x in inj) for g in gold[f]]
            counts.append(len(mask_filter(load(run / t / "clean" / f"{f}.jsonl"), clean_dir / f)))
        found[t], clean_counts[t] = hits, counts
        k = sum(hits)
        rate = 1000 * sum(counts) / sum(words[f] for f in files)
        out["tools"][t] = {
            "recall": round(k / n_gold, 3),
            "recall_ci95": wilson(k, n_gold),
            "clean_per_1k": round(rate, 2),
            "clean_per_1k_ci95": boot(counts, [words[f] for f in files], random.Random(0)),
        }

    for pair in filter(None, args.pairs.split(",")):
        a, b = pair.split(":")
        only_a = sum(1 for x, y in zip(found[a], found[b]) if x and not y)
        only_b = sum(1 for x, y in zip(found[a], found[b]) if y and not x)
        rng = random.Random(0)
        w = [words[f] for f in files]
        ca, cb = clean_counts[a], clean_counts[b]
        diffs = []
        for _ in range(DRAWS):
            idx = [rng.randrange(len(files)) for _ in files]
            ww = sum(w[i] for i in idx)
            diffs.append(1000 * (sum(ca[i] for i in idx) - sum(cb[i] for i in idx)) / ww)
        diffs.sort()
        out["pairs"][pair] = {
            "recall_diff": round((sum(found[a]) - sum(found[b])) / n_gold, 3),
            "found_only_by_a": only_a,
            "found_only_by_b": only_b,
            "mcnemar_p": round(binom_two_sided(only_a, only_b), 4),
            "clean_per_1k_diff": round(out["tools"][a]["clean_per_1k"] - out["tools"][b]["clean_per_1k"], 2),
            "clean_per_1k_diff_ci95": (round(diffs[int(0.025 * DRAWS)], 2), round(diffs[int(0.975 * DRAWS)], 2)),
        }

    for t in tools:
        logs = list((run / t / "logs").glob("*/*.jsonl")) if (run / t / "logs").is_dir() else []
        if not logs:
            continue
        rel = collections.Counter()
        for lp in logs:
            for line in lp.read_text().splitlines():
                rec = json.loads(line)
                rel["requests"] += 1
                if "dropped" in rec:  # flag-only (flagcheck --log)
                    for raw in rec.get("raw") or []:
                        try:
                            rel["quotes_returned"] += len(json.loads(raw)["flags"])
                        except (ValueError, KeyError, TypeError):
                            rel["unparsable_replies"] += 1
                    for d in rec["dropped"]:
                        rel[f"dropped: {d['why']}"] += 1
                else:  # suggest.py
                    rel["request_errors"] += bool(rec.get("error"))
                    rel["missing_paragraphs"] += len(rec.get("missing") or [])
                    rel["extra_paragraphs"] += len(rec.get("extra") or [])
        if rel["quotes_returned"]:
            rel_d = dict(rel)
            rel_d["quote_not_found_share"] = round(rel["dropped: quote not found"] / rel["quotes_returned"], 4)
            out["reliability"][t] = rel_d
        else:
            out["reliability"][t] = dict(rel)

    (run / "stats.json").write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
