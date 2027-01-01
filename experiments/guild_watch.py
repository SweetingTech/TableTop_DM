"""Read-only loopback host view of three ongoing isolated experiments."""

from __future__ import annotations

import argparse
import json
import secrets
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from experiments.guild_replay import describe

SCENES = {
    "fixed": "Ashen Company · Dinner",
    "home": "Cornerstone · Home",
    "caravan": "Caravan escort",
}


def snapshot(path: Path) -> dict[str, Any]:
    """Project receipts only. Never serve the raw ledger or private checkpoint files."""
    time = 0
    lines = []
    active = set()
    state = "Waiting for table"
    if path.is_file():
        with path.open("rb") as stream:
            for raw in stream:
                if not raw.endswith(b"\n"):
                    break
                event = json.loads(raw)
                name = event.get("actor", "")
                kind = event["kind"]
                time = max(time, event.get("world", 0))
                if kind == "start":
                    state = "Live"
                elif kind == "tick" and "attention" in event:
                    active = {n for n, s in event["attention"].items() if s == "deliberating"}
                elif kind == "preparing":
                    active.add(name)
                elif kind in ("proposal", "suspended", "expired"):
                    active.discard(name)
                elif kind == "action":
                    lines.append([event["world"], name, describe(event), "text" in event["fields"]])
                elif kind in ("close", "verified"):
                    active.clear()
                    state = "Checking receipts" if kind == "close" else "Verified"
    return dict(time=time, lines=lines, thinking=sorted(active), state=state)


PAGE = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Guild Master · Three live tables</title><style>
*{box-sizing:border-box}body{background:#151b20;color:#f3eee4;font:16px system-ui;margin:2vw}
h1{font:32px Georgia;margin:10px 0}header{display:flex;flex-wrap:wrap;gap:1.2em;align-items:center}
main{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(340px,100%),1fr));gap:1rem}
section{background:#202930;border-radius:10px;padding:1em;min-width:0}
h2{font:24px Georgia;margin:0 0 .4em}output,b{color:#f6c990}
aside{color:#a8d5ce;min-height:3.2em;margin:.5em 0}
article{max-height:65vh;overflow:auto;overflow-wrap:anywhere;padding-right:6px}
p{margin:.3em 0;padding:.55em;border-top:1px solid #354149;line-height:1.45}
.work{color:#c2cdd6;font-size:.89rem}time{font-size:.78rem;color:#9ab5bf}
button{background:#f6c990;padding:.55em .8em;border-radius:6px}#error{color:#ff9a82}
</style><header><h1>Guild Master · Live</h1><span>Host view · 1×</span>
<label><input id="only" type="checkbox"> Speech only</label>
<label><input id="follow" type="checkbox" checked> Follow live</label>
<span id="error" role="alert"></span></header><main></main>
<script>
const table=new Map(), stamp=t=>Math.floor(t/60)+':'+String(t%60).padStart(2,'0');
const el=(parent,tag,value='')=>{const e=document.createElement(tag);e.textContent=value;
parent.append(e);return e};
async function update(){
try{const r=await fetch(location.pathname+'events',{cache:'no-store'});
if(!r.ok)throw Error();const games=await r.json();
document.querySelector('#error').textContent='';
for(const [name,g] of Object.entries(games)){
if(!table.has(name)){
 const s=el(document.querySelector('main'),'section');el(s,'h2',name);
 const box={clock:el(s,'output'),people:el(s,'aside'),lines:el(s,'article'),count:0};
 box.lines.tabIndex=0;table.set(name,box)}
const v=table.get(name);
v.clock.textContent=stamp(g.time)+' · '+g.state+' · '+g.lines.length+' actions';
v.people.textContent=g.thinking.length?'Thinking · '+g.thinking.join(', '):'';
const only=document.querySelector('#only').checked;
if(v.only!==only){v.lines.replaceChildren();v.count=0;v.only=only}
for(const [t,n,body,speech] of g.lines.slice(v.count)){
 if(only&&!speech)continue;
 const p=el(v.lines,'p');if(!speech)p.className='work';el(p,'time',stamp(t)+' ');
 el(p,'b',n+'  ');p.append(document.createTextNode(body))}
v.count=g.lines.length;
if(document.querySelector('#follow').checked)v.lines.scrollTop=v.lines.scrollHeight;
}}catch{document.querySelector('#error').textContent='Live view disconnected. Retrying…'}
setTimeout(update,1200)}
update()</script></html>"""


def serve(root: Path) -> ThreadingHTTPServer:
    key = "/" + secrets.token_urlsafe(25) + "/"

    class Watch(BaseHTTPRequestHandler):
        def log_message(self, *args: Any) -> None:
            pass

        def do_GET(self) -> None:
            if self.headers.get("Host") != f"127.0.0.1:{server.server_port}":
                self.send_error(403)
                return
            if self.path == key:
                content = PAGE.encode()
                kind = "text/html"
            elif self.path == key + "events":
                content = json.dumps(
                    {label: snapshot(root / k / "ledger.jsonl") for k, label in SCENES.items()}
                ).encode()
                kind = "application/json"
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", kind + "; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                "connect-src 'self'; frame-ancestors 'none'",
            )
            self.end_headers()
            self.wfile.write(content)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Watch)
    webbrowser.open(f"http://127.0.0.1:{server.server_port}{key}")
    return server


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    with serve(parser.parse_args().root) as server:
        server.serve_forever()
