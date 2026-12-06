#!/usr/bin/env python3
"""Map flags from a run on the packed W&I corpus back to per-essay files.

Usage: bench/unpack.py PACKED_RUN RUN TOOL [TOOL ...]
Reads runs/<PACKED_RUN>/<tool>/{clean,injected}/<level>.txt.jsonl and writes
runs/<RUN>/<tool>/{clean,injected}/<essay>.txt.jsonl (offsets per essay).
A flag crossing an essay boundary is cut at the boundary.
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main() -> None:
    packed, run, tools = ROOT / "runs" / sys.argv[1], ROOT / "runs" / sys.argv[2], sys.argv[3:]
    idx = json.loads((ROOT / "corpus" / "wi" / "packed.json").read_text())["levels"]
    for tool in tools:
        for variant, key in (("clean", "clean"), ("injected", "original")):
            for level, v in idx.items():
                flags = [json.loads(l) for l in (packed / tool / variant / f"{level}.txt.jsonl").read_text().splitlines()]
                for e in v[key]:
                    mine = []
                    for f in flags:
                        s, t = max(f["start"], e["start"]), min(f["end"], e["end"])
                        if s < t:
                            mine.append({**f, "start": s - e["start"], "end": t - e["start"]})
                    out = run / tool / variant / f"{e['file']}.jsonl"
                    out.parent.mkdir(parents=True, exist_ok=True)
                    out.write_text("".join(json.dumps(x) + "\n" for x in mine))
        print(tool, "unpacked")


if __name__ == "__main__":
    main()
