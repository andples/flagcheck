#!/usr/bin/env python3
"""Build the W&I+LOCNESS v2.1 dev set (BEA-2019) as a benchmark corpus "wi".

Real learner errors, annotated by people. Each dev essay becomes:
  data/wi/original/<id>.txt          the essay as written (the "injected" side)
  data/wi/original/<id>.txt.gold.jsonl   one line per annotated edit, byte span
                                     in the original, type = CEFR level
                                     (A, B, C, or N for native LOCNESS)
  data/wi/clean/<id>.txt             the essay with every edit applied
                                     (a false-flag check on corrected text)
Zero-width edits (insertions) get a gold span covering the tokens on both
sides, so a flag on either neighbour counts (detection, not correction).

Licence (data/wi/wi+locness/licence.wi.txt, license.locness.txt):
non-commercial research only, no redistribution. Never commit data/wi or
runs on it; publish scores and excerpts under 100 words only.

.txt files are checked as flagcheck's unknown format (no markup).
Usage: bench/wi.py  (after downloading the archive to data/wi/)
"""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "data" / "wi" / "wi+locness" / "json"
OUT = ROOT / "data" / "wi"
MANIFEST = ROOT / "corpus" / "wi" / "manifest.json"


def byte(text: str, i: int) -> int:
    return len(text[:i].encode())


SEP = "\n\n"


def pack(papers: list[dict]) -> None:
    """For the local baselines (LTeX+ starts a JVM per file; Harper fails on
    some short files): one file per level, essays joined by a blank line,
    gold shifted. bench/unpack.py maps flags back to the essays."""
    index = {"sep": SEP, "levels": {}}
    for level in "ABCN":
        mine = [p for p in papers if p["level"] == level]
        for variant, sub in (("clean", "clean"), ("original", "original")):
            parts, offs, gold, pos = [], [], [], 0
            for p in mine:
                b = (OUT / sub / p["file"]).read_bytes()
                offs.append({"file": p["file"], "start": pos, "end": pos + len(b)})
                if variant == "original":
                    for line in (OUT / sub / f"{p['file']}.gold.jsonl").read_text().splitlines():
                        g = json.loads(line)
                        g["start"] += pos
                        g["end"] += pos
                        gold.append(g)
                parts.append(b)
                pos += len(b) + len(SEP.encode())
            d = OUT.parent / "wi-packed" / variant
            d.mkdir(parents=True, exist_ok=True)
            (d / f"{level}.txt").write_bytes(SEP.encode().join(parts))
            if variant == "original":
                (d / f"{level}.txt.gold.jsonl").write_text("".join(json.dumps(g) + "\n" for g in gold))
            index["levels"].setdefault(level, {})[variant] = offs
        index["levels"][level]["prose_words"] = sum(p["prose_words"] for p in mine)
    (MANIFEST.parent / "packed.json").write_text(json.dumps(index, indent=1) + "\n")


def main() -> None:
    (OUT / "original").mkdir(parents=True, exist_ok=True)
    (OUT / "clean").mkdir(parents=True, exist_ok=True)
    papers, skipped = [], 0
    for level in "ABCN":
        for line in (SRC / f"{level}.dev.json").read_text().splitlines():
            d = json.loads(line)
            text = d["text"]
            edits = [e for e in d["edits"][0][1] if e[2] is not None]  # None = no correction given
            skipped += len(d["edits"][0][1]) - len(edits)
            name = f"{d['id']}.txt"
            gold = []
            for s, e, corr in edits:
                if s == e:  # insertion: neighbouring tokens on both sides
                    left = [m for m in re.finditer(r"\S+", text[:s])]
                    right = re.search(r"\S+", text[e:])
                    s2 = left[-1].start() if left else s
                    e2 = e + right.end() if right else e
                    s, e = s2, max(e2, s2 + 1)
                gold.append({"start": byte(text, s), "end": byte(text, e), "type": level,
                             "original": text[s:e], "correction": corr})
            clean = text
            for s, e, corr in sorted(edits, key=lambda x: -x[0]):
                clean = clean[:s] + corr + clean[e:]
            (OUT / "original" / name).write_text(text)
            (OUT / "original" / f"{name}.gold.jsonl").write_text("".join(json.dumps(g) + "\n" for g in gold))
            (OUT / "clean" / name).write_text(clean)
            papers.append({"id": d["id"], "file": name, "level": level, "cefr": d.get("cefr"),
                           "prose_words": len(text.split()), "clean_words": len(clean.split()),
                           "edits": len(gold)})
    MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST.write_text(json.dumps({
        "source": "BEA-2019 W&I+LOCNESS v2.1 dev, https://www.cl.cam.ac.uk/research/nl/bea2019st/",
        "licence": "non-commercial research; no redistribution (see data/wi/wi+locness/licence*)",
        "edits_without_correction_skipped": skipped,
        "papers": papers}, indent=1) + "\n")
    pack(papers)
    print(len(papers), "essays,", sum(p["prose_words"] for p in papers), "words,",
          sum(p["edits"] for p in papers), "edits,", skipped, "skipped")


if __name__ == "__main__":
    main()
