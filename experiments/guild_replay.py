"""Build an offline host-only viewer. Never distribute its data as a player projection."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from experiments.guild_report import load, report

Data = dict[str, Any]


def describe(row: Data) -> str:
    f = row["fields"]
    if "text" in f:
        return f["text"]
    if "dx" in f:
        x, y = row["origin"]
        return f"Step to ({x + f['dx']}, {y + f['dy']})"
    if "kind" in f:
        period = f" · {f['seconds']}s" if f.get("seconds") else ""
        return f"{f['op']} {f['kind']}{period}"
    if "choice_id" in f:
        return f"Choice {f['scene_id']} / {f['choice_id']}"
    return row["action"]


def timeline(rows: list[Data]) -> Data:
    summary = report(rows)
    start = next(r for r in rows if r["kind"] == "start")
    acts = {r["event"]: r for r in rows if r["kind"] == "action"}
    keys = {event: f"A{i:04d}" for i, event in enumerate(acts, 1)}
    lines = []
    for r in rows:
        k = r["kind"]
        n = r.get("actor", "")
        meta = ""
        viewer = ""
        if k == "action":
            body = describe(r)
            meta = keys[r["event"]]
            if "sequence" in r:
                k = "speech"
                meta += " · " + r["fields"]["volume"] + " · " + r["target"]
            for key, label in (("previous", "continues"), ("reply", "answers")):
                if r.get(key):
                    meta += " · " + label + " " + keys[r[key]]
            others = [w for w in r["perceived"] if w != n]
            meta += " · grants " + (", ".join(others) or "none")
        elif k == "received":
            viewer = n
            n = r.get("speaker", "")
            body = r.get("text") or " ".join([r.get("operation", ""), r["behavior"]]).strip()
            meta = keys[r["source"]]
            if "text" in r:
                k = "heard"
            else:
                k = "seen"
        elif k == "bond":
            body = r["text"]
            meta = "private to " + r["recipient"]
        elif k in ("assessment", "reconsider", "recall"):
            body = str(r.get("decision") or r.get("reason") or "recall")
            meta = r["intent"] + (f" · {r['age']}s" if "age" in r else "")
        elif k in ("proposal", "finished", "discarded", "silence", "preparing"):
            body = str(r.get("action") or r.get("activity") or r.get("mode") or r.get("reason"))
        elif k in ("paused", "resumed", "abandoned", "began", "deferred"):
            body = "voice " + r["sequence"][:8]
        else:
            continue
        lines.append([r["world"], r["at"][11:23], k, n, body, meta, viewer])
    return dict(duration=summary["world"], cast=start["cast"], lines=lines)


PAGE = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy"
 content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<title>Guild Master · Conversation replay</title>
<style>
*{box-sizing:border-box}body{margin:auto;padding:0 4vw 2rem;max-width:1060px;background:#101820;
color:#faf1d6;font:16px/1.5 system-ui}
header{position:sticky;top:0;background:#101820;padding:1rem 0}
h1{font:normal 1.8rem Georgia;margin:.2rem 0}small{color:#bdc9cf}
nav{display:flex;flex-wrap:wrap;gap:.55rem;margin:.85rem 0}
button,select,input{border:1px solid #58717c;background:#1d303d;color:inherit;padding:.5rem;
font:inherit;max-width:100%;border-radius:.4rem}
button{background:#e0bd75;color:#192731;width:5em;cursor:pointer}
input[type=range]{width:100%;accent-color:#e0bd75;margin:0;padding:0}main{overflow:auto;height:54vh}
article{padding:.7rem;border-top:1px solid #293d4a;overflow-wrap:anywhere}b{color:#e0bd75}
.speech,.heard{background:#19323a}.discarded{color:#ffc1ac}.proposal{color:#c9b4ed}
</style><header><small>GUILD MASTER　/　TRIAL 03　 ·　 PRIVATE HOST COPY</small>
<h1>Life between decisions</h1>
<small>Includes every perspective. A grant permits perception.
 Observer views only show recorded receipts plus own actions.</small>
<nav><select id="scene" aria-label="Scene"></select>
<select id="eye" aria-label="Perspective"></select>
<select id="mode" aria-label="Filter"><option value="">All records</option>
<option value="words">Dialogue</option><option value="acts">Accepted actions</option>
<option value="plan">Proposals and discards</option></select>
<input id="find" placeholder="Search released lines" type="search" aria-label="Search"></nav>
<nav><button id="play">Play</button><select id="rate" aria-label="Replay speed">
<option>0.25</option><option selected>1</option><option>2</option>
<option>5</option><option>20</option></select>
<output id="time"></output></nav>
<input id="cursor" type="range" min="0" aria-label="Simulated second"></header>
<main tabindex="0" aria-label="Timeline"></main>
<script>
const data=__RECORDS__, $=id=>document.getElementById(id),
scene=$('scene'),eye=$('eye'),mode=$('mode'),query=$('find'),cursor=$('cursor'),
board=document.querySelector('main'),play=$('play'),clock=$('time');
let pos=0,running=false,last=0,current;
const stamp=t=>Math.floor(t/60)+':'+String(Math.floor(t%60)).padStart(2,'0');
const types={words:['heard','speech','bond'],acts:['speech','action'],
plan:['proposal','discarded']};
function draw(){
  cursor.value=String(Math.floor(pos));board.replaceChildren();
  let hits=0;
  const q=query.value.trim().toLowerCase(), view=eye.value;
  for(const [t,utc,k,n,msg,detail,recipient] of current.lines){
    if(t>pos || (mode.value && !types[mode.value].includes(k)))continue;
    const own=n===view&&types.acts.includes(k);
    if(view ? recipient!==view&&!own&&!(view==='Rowan'&&k==='bond') : !!recipient)continue;
    const meta=own?'own action':detail;
    if(q&&![msg,n,meta,k].join(' ').toLowerCase().includes(q))continue;
    const item=document.createElement('article'), tag=document.createElement('small'),
name=document.createElement('b');
    item.className=k; tag.textContent=[stamp(t),utc+' UTC',k,meta].filter(Boolean).join(' · ');
    name.textContent=n?n+'  ':'';
    item.append(tag,document.createElement('br'),name,document.createTextNode(msg));
board.append(item);hits++;
  }
  clock.textContent=stamp(pos)+' / '+stamp(current.duration)+' · '+hits+' records · '
+$('rate').value+'×';
  if(!hits)board.textContent='No matching records by this time.';
  board.scrollTop=board.scrollHeight;
}
function stop(){running=false;play.textContent='Play'}
function frame(now){
  if(!running)return;
  const before=Math.floor(pos);
  pos=Math.min(current.duration,pos+(now-last)*Number($('rate').value)/1000); last=now;
  if(Math.floor(pos)!==before)draw();
  if(pos>=current.duration)stop();else requestAnimationFrame(frame);
}
function loadScene(){
  stop();current=data[scene.value];pos=current.duration;cursor.max=String(pos);
  eye.replaceChildren(new Option('Host · all records',''));
  for(const n of current.cast)eye.add(new Option(n,n));
  draw();
}
for(const k in data)scene.add(new Option(({fixed:'Ashen dinner',
home:'Cornerstone at home',caravan:'Caravan escort'})[k]||k,k));
scene.onchange=loadScene;eye.onchange=mode.onchange=query.oninput=$('rate').onchange=draw;
cursor.oninput=()=>{stop();pos=Number(cursor.value);draw()};
play.onclick=()=>{
  if(running){stop();return}
  if(pos>=current.duration)pos=0;
  running=true;last=performance.now();play.textContent='Pause';draw();requestAnimationFrame(frame);
};
loadScene();
</script></html>"""


def render(games: dict[str, Data]) -> str:
    return PAGE.replace("__RECORDS__", json.dumps(games).replace("<", "\\u003c"))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    games = {p.parent.name: timeline(load(p)) for p in sorted(args.root.glob("*/ledger.jsonl"))}
    if not games:
        parser.error("No completed scenes")
    with (args.root / "Trial04-Replay.html").open("x", encoding="utf8") as file:
        file.write(render(games))


if __name__ == "__main__":
    main()
