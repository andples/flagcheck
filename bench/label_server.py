#!/usr/bin/env python3
"""Local labelling page for the owner (stdlib only).

Two tasks, both blind (no tool names are ever sent to the page):
  flags       bench/runs/<run>/sheet.csv           -> labels-owner.csv
              G genuine / O optional / F false / M markup
  injections  bench/runs/<run>/injection_check.csv -> injection-owner.csv
              E still an error / C correct English (invalid injection)

Items from sheet-subset.csv come first, so a partial session still
overlaps the second Claude labeller. Every key press is saved.

Usage: bench/label_server.py RUN [--port 7385]
"""

import argparse
import csv
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent

TASKS = {
    "flags": {"src": "sheet.csv", "out": "labels-owner.csv", "keys": {"g": "G", "o": "O", "f": "F", "m": "M"},
              "legend": "G genuine · O optional · F false · M markup"},
    "injections": {"src": "injection_check.csv", "out": "injection-owner.csv", "keys": {"e": "E", "c": "C"},
                   "legend": "E still an error · C correct English"},
}

PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>Labelling</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>
:root{--bg:#fafaf7;--fg:#1d1d1b;--mut:#77756e;--hl:#ffe08a;--card:#fff;--line:#e3e1d9}
@media(prefers-color-scheme:dark){:root{--bg:#161614;--fg:#e9e7e0;--mut:#8f8c84;--hl:#6b5512;--card:#1f1f1c;--line:#33322e}}
body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 ui-sans-serif,system-ui,sans-serif}
main{max-width:860px;margin:0 auto;padding:16px}
nav{display:flex;gap:12px;align-items:center;color:var(--mut);font-size:13px;flex-wrap:wrap}
nav a{color:inherit}nav a.on{color:var(--fg);font-weight:600}
.card{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:16px;margin:12px 0}
pre{white-space:pre-wrap;word-break:break-word;font:14px/1.55 ui-monospace,Menlo,monospace;margin:0}
mark{background:var(--hl);color:inherit;padding:1px 2px;border-radius:3px}
.keys{display:flex;gap:8px;flex-wrap:wrap;margin:12px 0}
button{font:inherit;padding:8px 14px;border:1px solid var(--line);border-radius:6px;background:var(--card);color:var(--fg);cursor:pointer}
button.sel{outline:2px solid var(--fg)}
input{width:100%;box-sizing:border-box;font:inherit;padding:8px;border:1px solid var(--line);border-radius:6px;background:var(--card);color:var(--fg)}
.meta{color:var(--mut);font-size:13px}
</style></head><body><main>
<nav id="nav"></nav><div class="meta" id="meta"></div>
<div class="card"><pre id="ctx"></pre></div>
<div class="keys" id="keys"></div>
<input id="note" placeholder="note">
<div class="meta" id="legend" style="margin-top:8px"></div>
</main><script>
let task=new URLSearchParams(location.search).get('task')||'flags', items=[], labels={}, i=0, cfg={};
const $=id=>document.getElementById(id);
async function load(){
  const r=await (await fetch('/api?task='+task)).json(); items=r.items; labels=r.labels; cfg=r.cfg;
  i=items.findIndex(x=>!labels[x.id]); if(i<0)i=0; render();
}
function render(){
  $('nav').innerHTML=['flags','injections'].map(t=>`<a href="?task=${t}" class="${t==task?'on':''}">${t}</a>`).join('')
    +` <span>${Object.keys(labels).length} / ${items.length}</span>`;
  const it=items[i]; if(!it){$('ctx').textContent='';return}
  $('meta').textContent=`${i+1} / ${items.length} · ${it.paper}`+(it.changed?` · ${it.changed}`:'');
  // sheet.py pads the span with one space on each side; drop the padding.
  const c=it.context.replace(' ⟦','⟦').replace('⟧ ','⟧'), a=c.indexOf('⟦'), b=c.indexOf('⟧');
  const esc=s=>s.replace(/[&<>]/g,m=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[m])).replaceAll(' ⏎ ','\\n');
  $('ctx').innerHTML=esc(c.slice(0,a))+'<mark>'+esc(c.slice(a+1,b))+'</mark>'+esc(c.slice(b+1));
  const cur=labels[it.id]||{};
  $('keys').innerHTML=Object.entries(cfg.keys).map(([k,v])=>`<button class="${cur.label==v?'sel':''}" onclick="set('${v}')">${v}</button>`).join('')
    +'<button onclick="go(-1)">←</button><button onclick="go(1)">→</button>';
  $('note').value=cur.note||''; $('legend').textContent=cfg.legend;
}
async function set(v){
  const it=items[i]; labels[it.id]={label:v,note:$('note').value};
  await fetch('/api?task='+task,{method:'POST',body:JSON.stringify({id:it.id,label:v,note:$('note').value})});
  go(1);
}
function go(d){i=Math.max(0,Math.min(items.length-1,i+d));render()}
document.addEventListener('keydown',e=>{
  if(e.target.id=='note'){if(e.key=='Enter'){e.target.blur()}return}
  const v=cfg.keys&&cfg.keys[e.key.toLowerCase()]; if(v){set(v);return}
  if(e.key=='ArrowLeft')go(-1); if(e.key=='ArrowRight')go(1);
});
load();
</script></body></html>"""


def make_handler(run: Path):
    def items(task: str) -> list[dict]:
        rows = list(csv.DictReader(open(run / TASKS[task]["src"])))
        if task == "flags":
            for r in rows:
                r.pop("label", None), r.pop("note", None)
            first = set()
            sub = run / "sheet-subset.csv"
            if sub.exists():
                first = {r["id"] for r in csv.DictReader(open(sub))}
            rows.sort(key=lambda r: (r["id"] not in first, r["id"]))
        else:
            for r in rows:
                r["id"] = f"{r['paper']}:{r['start']}"
                r.pop("still_correct", None)
        return rows

    def read_labels(task: str) -> dict:
        p = run / TASKS[task]["out"]
        if not p.exists():
            return {}
        return {r["id"]: {"label": r["label"], "note": r["note"]} for r in csv.DictReader(open(p))}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def send(self, body: bytes, ctype: str):
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def task(self) -> str:
            t = self.path.split("task=")[-1] if "task=" in self.path else "flags"
            return t if t in TASKS else "flags"

        def do_GET(self):
            if self.path.startswith("/api"):
                t = self.task()
                cfg = {k: v for k, v in TASKS[t].items() if k in ("keys", "legend")}
                body = json.dumps({"items": items(t), "labels": read_labels(t), "cfg": cfg}).encode()
                self.send(body, "application/json")
            else:
                self.send(PAGE.encode(), "text/html; charset=utf-8")

        def do_POST(self):
            t = self.task()
            d = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            labels = read_labels(t)
            labels[str(d["id"])] = {"label": str(d["label"])[:1], "note": str(d.get("note", ""))[:300]}
            p = run / TASKS[t]["out"]
            tmp = p.with_suffix(".tmp")
            with open(tmp, "w", newline="") as fh:
                w = csv.writer(fh)
                w.writerow(["id", "label", "note"])
                for k in sorted(labels):
                    w.writerow([k, labels[k]["label"], labels[k]["note"]])
            tmp.replace(p)
            self.send(b"{}", "application/json")

    return H


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    ap.add_argument("--port", type=int, default=7385)
    a = ap.parse_args()
    run = ROOT / "runs" / a.run
    ThreadingHTTPServer(("127.0.0.1", a.port), make_handler(run)).serve_forever()


if __name__ == "__main__":
    main()
