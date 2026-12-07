#!/usr/bin/env python3
"""E5 typing replay: drive the real language server over LSP stdio and
measure what a writer would see.

Two modes, each with a fresh server process (empty in-memory cache):

  open    didOpen the whole paper; time to first and to last diagnostics
          of the full check, and its cost.
  replay  didOpen the paper with K paragraphs removed (this is the
          first-open full check), then re-type those paragraphs character
          by character with incremental didChange, in real time.

Typing model (seeded): a key every uniform(0.15, 0.45) s (mean 0.3 s,
40 wpm at 5 characters per word); a pause of uniform(2, 8) s after each
sentence end; a hesitation of uniform(1, 3) s at 5 % of word boundaries;
a pause of uniform(20, 60) s after each paragraph.

Everything is timed on this process's monotonic clock: keystrokes as
sent, publishDiagnostics and logMessage as received. Each successful
request makes one server log record (usage, latency_ms) and one INFO
logMessage, in that order; the request's start is the logMessage time
minus latency_ms.

  ANTHROPIC_API_KEY=... python3 -I bench/replay.py replay PAPER.tex OUT_DIR
      [--minutes 9] [--seed 1] [--max-paragraphs 4]
  python3 -I bench/replay.py report OUT_DIR... > summary.json
"""

import argparse
import bisect
import json
import os
import random
import re
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BIN = ROOT / "target" / "release" / "flagcheck"
# Haiku 5.5, USD per million tokens (same as bench/run.py PRICE).
PRICE = {"input": 0.10, "output": 0.50, "cache_read": 0.01, "cache_write_5m": 0.125}
DEBOUNCE_MS = 1500

KEY = (0.15, 0.45)
SENTENCE = (2.0, 8.0)
HESITATE_P, HESITATE = 0.05, (1.0, 3.0)
PARAGRAPH = (20.0, 60.0)


# --- LSP client --------------------------------------------------------------


class Lsp:
    def __init__(self, cwd: Path):
        self.t0 = time.monotonic()
        self.proc = subprocess.Popen(
            [str(BIN)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=open(cwd / "server.stderr", "wb"), cwd=cwd,
        )
        self.events = []  # (t, kind, payload)
        self.lock = threading.Lock()
        self.responses = {}
        self.next_id = 1
        threading.Thread(target=self._read, daemon=True).start()

    def now(self) -> float:
        return time.monotonic() - self.t0

    def _send(self, msg: dict) -> None:
        body = json.dumps(msg).encode()
        self.proc.stdin.write(b"Content-Length: %d\r\n\r\n" % len(body) + body)
        self.proc.stdin.flush()

    def _read(self) -> None:
        out = self.proc.stdout
        while True:
            length = None
            while True:
                line = out.readline()
                if not line:
                    return
                line = line.strip()
                if not line:
                    break
                k, _, v = line.decode().partition(":")
                if k.lower() == "content-length":
                    length = int(v)
            msg = json.loads(out.read(length))
            t = self.now()
            method = msg.get("method")
            if method and "id" in msg:  # server -> client request
                self._send({"jsonrpc": "2.0", "id": msg["id"], "result": None})
            with self.lock:
                if method == "textDocument/publishDiagnostics":
                    p = msg["params"]
                    self.events.append((t, "publish", {"version": p.get("version"), "n": len(p["diagnostics"])}))
                elif method == "window/logMessage":
                    self.events.append((t, "log", msg["params"]))
                elif method == "window/showMessage":
                    self.events.append((t, "show", msg["params"]))
                elif "id" in msg and not method:
                    self.responses[msg["id"]] = msg

    def request(self, method: str, params: dict) -> dict:
        i = self.next_id
        self.next_id += 1
        self._send({"jsonrpc": "2.0", "id": i, "method": method, "params": params})
        while i not in self.responses:
            time.sleep(0.01)
        return self.responses.pop(i)

    def notify(self, method: str, params: dict) -> None:
        self._send({"jsonrpc": "2.0", "method": method, "params": params})

    def mark(self, kind: str, payload=None) -> float:
        t = self.now()
        with self.lock:
            self.events.append((t, kind, payload))
        return t

    def wait_quiet(self, quiet: float, cap: float) -> None:
        """Wait until no server message for `quiet` seconds after at least one
        request finished (or `cap` seconds in total)."""
        start = self.now()
        while self.now() - start < cap:
            time.sleep(0.2)
            with self.lock:
                last = max((t for t, k, _ in self.events if k in ("publish", "log", "show")), default=start)
                done = any(k == "log" for t, k, _ in self.events if t >= start)
            if done and self.now() - last >= quiet:
                return

    def close(self) -> None:
        try:
            self.request("shutdown", None)
            self.notify("exit", None)
            self.proc.wait(timeout=10)
        except Exception:
            self.proc.kill()


def start(out: Path, uri: str) -> Lsp:
    lsp = Lsp(out)
    lsp.request("initialize", {
        "processId": os.getpid(),
        "rootUri": out.resolve().as_uri(),
        "capabilities": {"general": {"positionEncodings": ["utf-16"]}},
        "initializationOptions": {"log_path": str((out / "requests.jsonl").resolve())},
    })
    lsp.notify("initialized", {})
    return lsp


# --- paper preparation ---------------------------------------------------------


def blocks(text: str) -> list[tuple[int, int]]:
    """Character-index ranges of blank-line separated blocks."""
    out, pos = [], 0
    for m in re.finditer(r"\n[ \t]*\n", text):
        if m.start() > pos:
            out.append((pos, m.start()))
        pos = m.end()
    if pos < len(text):
        out.append((pos, len(text)))
    return out


def prose(s: str) -> bool:
    """A plain prose paragraph: 300-900 characters, no line starting with a
    command or comment, few maths dollars, mostly letters."""
    if not 300 <= len(s) <= 900:
        return False
    if any(l.lstrip().startswith(("\\", "%", "&", "$")) for l in s.splitlines()):
        return False
    if s.count("$") > 6 or "\\begin" in s or "\\item" in s:
        return False
    return sum(c.isalpha() or c == " " for c in s) / len(s) > 0.85


def plan_typing(par: str, rng: random.Random) -> list[tuple[str, float]]:
    """(character, wait after it) for one paragraph."""
    out = []
    for i, c in enumerate(par):
        nxt = par[i + 1] if i + 1 < len(par) else " "
        wait = rng.uniform(*KEY)
        if c in ".?!" and nxt.isspace():
            wait = rng.uniform(*SENTENCE)
        elif c == " " and rng.random() < HESITATE_P:
            wait = rng.uniform(*HESITATE)
        out.append((c, wait))
    out[-1] = (out[-1][0], rng.uniform(*PARAGRAPH))
    return out


def utf16(s: str) -> int:
    return len(s.encode("utf-16-le")) // 2


# --- modes -----------------------------------------------------------------------


def run_open(paper: Path, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    uri = paper.resolve().as_uri()
    lsp = start(out, uri)
    text = paper.read_text()
    t = lsp.mark("open", {"chars": len(text)})
    lsp.notify("textDocument/didOpen", {"textDocument": {"uri": uri, "languageId": "latex", "version": 1, "text": text}})
    lsp.wait_quiet(quiet=15, cap=600)
    lsp.mark("end")
    lsp.close()
    dump(lsp, out, {"mode": "open", "paper": paper.name, "chars": len(text)})


def run_replay(paper: Path, out: Path, minutes: float, seed: int, max_pars: int, limit: float | None) -> None:
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(f"{seed}:{paper.name}")
    full = paper.read_text()
    body = full.find("\\begin{document}")
    cands = [b for b in blocks(full) if b[0] > body and prose(full[b[0]:b[1]])]
    rng.shuffle(cands)
    chosen, plans, total = [], [], 0.0
    for b in cands:
        if len(chosen) >= max_pars or total >= minutes * 60:
            break
        p = plan_typing(full[b[0]:b[1]], rng)
        chosen.append(b)
        plans.append(p)
        total += sum(w for _, w in p)
    order = sorted(range(len(chosen)), key=lambda i: chosen[i][0])
    chosen = [chosen[i] for i in order]
    plans = [plans[i] for i in order]
    # Remove the chosen paragraphs (their surrounding blank lines stay).
    text, removed = full, 0
    inserts = []
    for a, b in chosen:
        text = text[: a - removed] + text[b - removed :]
        inserts.append(a - removed)
        removed += b - a
    meta = {
        "mode": "replay", "paper": paper.name, "chars": len(full), "seed": seed,
        "paragraphs": [{"start": a, "chars": b - a} for a, b in chosen],
        "planned_s": round(total, 1), "limit_s": limit,
    }
    print(f"{paper.name}: {len(chosen)} paragraphs, {sum(b - a for a, b in chosen)} chars, planned {total / 60:.1f} min",
          file=sys.stderr)

    uri = paper.resolve().as_uri()
    lsp = start(out, uri)
    lsp.mark("open", {"chars": len(text)})
    lsp.notify("textDocument/didOpen", {"textDocument": {"uri": uri, "languageId": "latex", "version": 1, "text": text}})
    # Assumption: the writer starts typing once the open check has finished.
    lsp.wait_quiet(quiet=10, cap=600)
    lsp.mark("typing")
    version = 1
    shift = 0  # characters inserted so far before later insertion points
    t_typing = time.monotonic()
    stopped = False
    for k, (pos, plan) in enumerate(zip(inserts, plans)):
        off = pos + shift
        before = text[:off]
        line = before.count("\n")
        col = utf16(before[before.rfind("\n") + 1 :])
        lsp.mark("paragraph", {"index": k, "chars": len(plan)})
        for c, wait in plan:
            version += 1
            lsp.notify("textDocument/didChange", {
                "textDocument": {"uri": uri, "version": version},
                "contentChanges": [{"range": {"start": {"line": line, "character": col},
                                              "end": {"line": line, "character": col}}, "text": c}],
            })
            lsp.mark("key", {"v": version, "wait": round(wait, 3)})
            text = text[:off] + c + text[off:]
            off += 1
            if c == "\n":
                line, col = line + 1, 0
            else:
                col += utf16(c)
            time.sleep(wait)
            if limit and time.monotonic() - t_typing >= limit:
                stopped = True
                break
        if stopped:
            break
        shift += len(plan)
    lsp.mark("end")
    assert stopped or text == full, "replayed text differs from the paper"
    lsp.close()
    dump(lsp, out, meta)


def dump(lsp: Lsp, out: Path, meta: dict) -> None:
    (out / "meta.json").write_text(json.dumps(meta, indent=1))
    with open(out / "events.jsonl", "w") as f:
        for t, k, p in lsp.events:
            f.write(json.dumps({"t": round(t, 4), "kind": k, "p": p}) + "\n")


# --- report ------------------------------------------------------------------------


def cost(u: dict) -> dict:
    tok = {
        "input": u.get("input_tokens", 0),
        "output": u.get("output_tokens", 0),
        "cache_read": u.get("cache_read_input_tokens", 0),
        "cache_write_5m": u.get("cache_creation_input_tokens", 0),
    }
    return {k: tok[k] * PRICE[k] / 1e6 for k in PRICE} | {"tokens": tok}


def requests(out: Path) -> list[dict]:
    """Server log records joined in order with their INFO logMessages."""
    recs = [json.loads(l) for l in (out / "requests.jsonl").read_text().splitlines()] if (out / "requests.jsonl").exists() else []
    events = [json.loads(l) for l in (out / "events.jsonl").read_text().splitlines()]
    infos = [e for e in events if e["kind"] == "log" and e["p"]["type"] == 3]
    ok = [r for r in recs if "error" not in r]
    assert len(ok) == len(infos), (out, len(ok), len(infos))
    res = []
    for r, e in zip(ok, infos):
        assert f"| {r['latency_ms']} ms" in e["p"]["message"], (r["latency_ms"], e["p"]["message"])
        us = [u for u in r["usage"] if u]
        c = [cost(u) for u in us]
        res.append({
            "end": e["t"], "start": e["t"] - r["latency_ms"] / 1000, "latency_ms": r["latency_ms"],
            "paragraphs": len(r["paragraphs"]),
            "usd": {k: sum(x[k] for x in c) for k in PRICE},
            "tokens": {k: sum(x["tokens"][k] for x in c) for k in PRICE},
        })
    errors = [r for r in recs if "error" in r]
    return res, errors


def pct(xs: list[float], q: float) -> float | None:
    if not xs:
        return None
    xs = sorted(xs)
    i = (len(xs) - 1) * q
    lo = int(i)
    return round(xs[lo] + (xs[min(lo + 1, len(xs) - 1)] - xs[lo]) * (i - lo), 3)


def sums(reqs: list[dict]) -> dict:
    usd = {k: sum(r["usd"][k] for r in reqs) for k in PRICE}
    tok = {k: sum(r["tokens"][k] for r in reqs) for k in PRICE}
    total = sum(usd.values())
    return {
        "requests": len(reqs), "usd": round(total, 5), "tokens": tok,
        "usd_by_kind": {k: round(v, 5) for k, v in usd.items()},
        "share": {k: round(v / total, 3) if total else None for k, v in usd.items()},
    }


def open_check(events: list[dict], reqs: list[dict], t_open: float, t_stop: float) -> dict:
    rs = [r for r in reqs if t_open <= r["start"] < t_stop]
    pubs = [e["t"] for e in events if e["kind"] == "publish" and t_open <= e["t"] < t_stop]
    first_req_end = min((r["end"] for r in rs), default=None)
    last_req_end = max((r["end"] for r in rs), default=None)
    after = lambda t: min((p for p in pubs if p >= t), default=None) if t is not None else None
    first, last = after(first_req_end), after(last_req_end)
    return {
        "first_diagnostics_s": round(first - t_open, 2) if first else None,
        "all_diagnostics_s": round(last - t_open, 2) if last else None,
        "paragraphs_checked": sum(r["paragraphs"] for r in rs),
        **sums(rs),
    }


def report_run(out: Path) -> dict:
    meta = json.loads((out / "meta.json").read_text())
    events = [json.loads(l) for l in (out / "events.jsonl").read_text().splitlines()]
    reqs, errors = requests(out)
    t = {e["kind"]: e["t"] for e in events if e["kind"] in ("open", "typing", "end")}
    res = {"meta": meta, "errors": len(errors)}
    if meta["mode"] == "open":
        res["open"] = open_check(events, reqs, t["open"], t["end"])
        return res
    res["open"] = open_check(events, reqs, t["open"], t["typing"])
    keys = [e for e in events if e["kind"] == "key"]
    typing_s = t["end"] - keys[0]["t"]
    typed = [r for r in reqs if r["start"] >= keys[0]["t"]]
    pubs = [e["t"] for e in events if e["kind"] == "publish"]
    # Pauses: gaps after a keystroke long enough for the debounce to fire.
    pauses = []
    for i, k in enumerate(keys):
        t_key = k["t"]
        t_next = keys[i + 1]["t"] if i + 1 < len(keys) else t["end"]
        if t_next - t_key < DEBOUNCE_MS / 1000:
            continue
        rs = [r for r in typed if t_key < r["start"] < t_next]
        p = {"gap_s": round(t_next - t_key, 2), "requests": len(rs), "kind": "paragraph" if i + 1 == len(keys) or k["p"]["wait"] >= 20 else "short"}
        done = [r for r in rs if r["end"] < t_next]
        if rs and len(done) == len(rs):
            last_end = max(r["end"] for r in done)
            pub = min((x for x in pubs if x >= last_end), default=None)
            if pub is not None and pub < t_next:
                p["delay_s"] = round(pub - t_key, 3)
        pauses.append(p)
    # Checks: one per pause (or keystroke interval) in which a request started.
    intervals = [k["t"] for k in keys] + [t["end"]]
    checks = 0
    j = 0
    starts = sorted(r["start"] for r in typed)
    for a, b in zip(intervals, intervals[1:]):
        hit = False
        while j < len(starts) and starts[j] < b:
            hit = hit or starts[j] >= a
            j += 1
        checks += hit
    delays = [p["delay_s"] for p in pauses if "delay_s" in p]
    hours = typing_s / 3600
    s = sums(typed)
    # A request fired by the debounce starts debounce_ms after a keystroke;
    # any other is a re-run chained straight after the previous request
    # (server.rs run() recursion), which does not wait for a pause.
    kt = [k["t"] for k in keys]
    for r in typed:
        i = bisect.bisect_left(kt, r["start"]) - 1
        r["after_key_s"] = r["start"] - kt[i]
    fired = [r for r in typed if r["after_key_s"] >= DEBOUNCE_MS / 1000 - 0.05]
    sf = sums(fired)
    res["typing"] = {
        "seconds": round(typing_s, 1),
        "keystrokes": len(keys),
        "checks": checks,
        "pauses_over_debounce": len(pauses),
        "pauses_with_check_done": len(delays),
        "pauses_check_unfinished": sum(1 for p in pauses if p["requests"] and "delay_s" not in p),
        "pauses_no_request": sum(1 for p in pauses if not p["requests"]),
        "delays_s": delays,
        "latency_ms": [r["latency_ms"] for r in typed],
        "paragraphs_per_request": [r["paragraphs"] for r in typed],
        "per_hour": {"checks": round(checks / hours, 1), "requests": round(len(typed) / hours, 1), "usd": round(s["usd"] / hours, 4)},
        **s,
        "debounce_fired": {"requests": len(fired), "per_hour": round(len(fired) / hours, 1),
                           "usd": sf["usd"], "usd_per_hour": round(sf["usd"] / hours, 4)},
    }
    return res


def aggregate(runs: list[dict]) -> dict:
    opens = [r for r in runs if r["meta"]["mode"] == "open"]
    reps = [r for r in runs if r["meta"]["mode"] == "replay"]
    ty = [r["typing"] for r in reps]
    secs = sum(x["seconds"] for x in ty)
    hours = secs / 3600
    delays = [d for x in ty for d in x["delays_s"]]
    lat = [l for x in ty for l in x["latency_ms"]]
    usd = {k: sum(x["usd_by_kind"][k] for x in ty) for k in PRICE}
    total = sum(usd.values())
    reqs = sum(x["requests"] for x in ty)
    return {
        "typing": {
            "minutes": round(secs / 60, 1),
            "keystrokes": sum(x["keystrokes"] for x in ty),
            "checks": sum(x["checks"] for x in ty),
            "requests": reqs,
            "checks_per_hour": round(sum(x["checks"] for x in ty) / hours, 1),
            "requests_per_hour": round(reqs / hours, 1),
            "pauses_over_debounce": sum(x["pauses_over_debounce"] for x in ty),
            "pauses_with_check_done": len(delays),
            "pauses_check_unfinished": sum(x["pauses_check_unfinished"] for x in ty),
            "pauses_no_request": sum(x["pauses_no_request"] for x in ty),
            "delay_s": {"median": pct(delays, 0.5), "p90": pct(delays, 0.9), "max": max(delays, default=None)},
            "delay_minus_debounce_s": {"median": pct([d - DEBOUNCE_MS / 1000 for d in delays], 0.5),
                                       "p90": pct([d - DEBOUNCE_MS / 1000 for d in delays], 0.9)},
            "request_latency_ms": {"median": pct(lat, 0.5), "p90": pct(lat, 0.9), "max": max(lat, default=None)},
            "usd": round(total, 5),
            "usd_per_hour": round(total / hours, 4),
            "usd_per_request": round(total / reqs, 6) if reqs else None,
            "cost_share": {k: round(v / total, 3) if total else None for k, v in usd.items()},
            "tokens": {k: sum(x["tokens"][k] for x in ty) for k in PRICE},
            "debounce_fired_only": {
                "requests": sum(x["debounce_fired"]["requests"] for x in ty),
                "requests_per_hour": round(sum(x["debounce_fired"]["requests"] for x in ty) / hours, 1),
                "usd_per_hour": round(sum(x["debounce_fired"]["usd"] for x in ty) / hours, 4),
            },
        },
        "open_trimmed_in_replay": [{"paper": r["meta"]["paper"], **{k: r["open"][k] for k in ("first_diagnostics_s", "all_diagnostics_s", "requests", "paragraphs_checked", "usd", "share")}} for r in reps],
        "open_whole_paper": [{"paper": r["meta"]["paper"], "chars": r["meta"]["chars"], **{k: r["open"][k] for k in ("first_diagnostics_s", "all_diagnostics_s", "requests", "paragraphs_checked", "usd", "share", "tokens")}} for r in opens],
        "errors": sum(r["errors"] for r in runs),
        "total_usd": round(total + sum(r["open"]["usd"] for r in runs), 4),
        "runs": runs,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["open", "replay", "report"])
    ap.add_argument("paths", nargs="+", type=Path)
    ap.add_argument("--minutes", type=float, default=9)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--max-paragraphs", type=int, default=4)
    ap.add_argument("--limit-seconds", type=float, help="stop typing after this long (pilot)")
    a = ap.parse_args()
    if a.mode == "report":
        print(json.dumps(aggregate([report_run(p) for p in a.paths]), indent=1))
        return
    if not os.environ.get("ANTHROPIC_API_KEY"):
        sys.exit("ANTHROPIC_API_KEY is not set")
    paper, out = a.paths
    if a.mode == "open":
        run_open(paper, out)
    else:
        run_replay(paper, out, a.minutes, a.seed, a.max_paragraphs, a.limit_seconds)


if __name__ == "__main__":
    main()
