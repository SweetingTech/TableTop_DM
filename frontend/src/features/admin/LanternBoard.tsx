import { useEffect, useRef, useState } from "react";
import { BookOpen, Expand, Minimize2, Play, Pause, Radio, History, ScrollText, MessagesSquare } from "lucide-react";
import { replayLantern, searchLantern, type LanternState, type LedgerPage, type Receipt,
  type Replay, type Traveller } from "./api";
import { colors, drawHarbor } from "./harbor";

type Mode = "Live" | "Context" | "Ledger" | "Replay";

const speech = "tabletop.dialogue.speak";

const speechTime=(line:Receipt)=>Math.min(4000,Math.max(1200,line.text.trim().split(/\s+/).length*220));

// Only presentations of existing receipts can wait here. This never assigns
// a speaking turn. Session changes, replay and reconnection start at rest.
function useLiveSpeech(session:string, lines:Receipt[]) {
  const latest=lines.at(-1)?.id ?? -1;
  const [shown,setShown]=useState<{session:string;through:number;lines:Receipt[]}>(
    {session,through:latest,lines:[]});
  if (session!==shown.session || latest<shown.through) {
    setShown({session,through:latest,lines:[]});
  } else if (latest>shown.through) {
    const added=session ? lines.filter(r=>r.id>shown.through && r.kind===speech) : [];
    // A large catch-up burst stays available in full in the transcript.
    setShown({session,through:latest,lines:[...shown.lines,...added].slice(-4)});
  }
  const current=shown.lines[0];
  useEffect(()=>{
    if (!current) return;
    const timer=window.setTimeout(()=>setShown(s=>s.lines[0]===current
      ? {...s,lines:s.lines.slice(1)} : s),speechTime(current));
    return ()=>window.clearTimeout(timer);
  },[current]);
  return current;
}

function SpokenWords({line}:{line:Receipt}) {
  const words=line.text.match(/\S+\s*/g) ?? [];
  const delay=(speechTime(line)-300)/Math.max(1,words.length);
  return <div className="harbor-words" role="group" aria-label={line.text}>
    {words.map((word,i)=><span key={i} aria-hidden="true"
      style={{animationDelay:Math.round(i*delay)+"ms"}}>{word}</span>)}
  </div>;
}

function Chart({sites, roster, focus, lines, voice, streaming}: {
  sites: Record<string, number[]>; roster:Traveller[]; focus:string; lines:Receipt[]; voice?:Receipt;
  streaming:boolean;
}) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const bubble = useRef<HTMLDivElement>(null);
  const previous = useRef<Traveller[]>([]);
  useEffect(() => {
    const el = canvas.current;
    if (!el || !window.ResizeObserver) return;
    const from = previous.current;
    const trails:Record<string,{x:number; y:number}[]> = {};
    for (const line of lines.slice(-48)) {
      if (line.position) (trails[line.name] ??= []).push(line.position);
    }
    const start = performance.now();
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let frame = 0;
    function paint(now:number) {
      const ratio = reduced ? 1 : Math.min(1, Math.max(0, (now-start)/530));
      let moving = false;
      const actors = roster.map(hero => {
        const origin = from.find(p=>p.name===hero.name);
        if (!origin) return hero;
        const dx=hero.x-origin.x, dy=hero.y-origin.y;
        // Scrubbing across multiple rooms must never invent a path.
        if ((!dx && !dy) || Math.hypot(dx,dy)>1.5 || ratio===1) return hero;
        moving = true;
        const t=ratio*ratio*(3-2*ratio);
        return {...hero,x:origin.x+dx*t,y:origin.y+dy*t};
      });
      drawHarbor(el!,sites,actors,trails,focus,voice,bubble.current);
      previous.current = actors;
      if (moving) frame = requestAnimationFrame(paint);
    }
    paint(start);
    const observer = new ResizeObserver(()=>drawHarbor(el,sites,previous.current,trails,focus,voice,bubble.current));
    observer.observe(el);
    return ()=>{ observer.disconnect(); cancelAnimationFrame(frame); };
  }, [focus,lines,roster,sites,voice]);
  return <>
    <canvas ref={canvas} aria-label="Harbor map" role="img">The company’s positions are listed below the chart.</canvas>
    {voice && <div ref={bubble} className="harbor-bubble" role="status" aria-label="Map dialogue" tabIndex={0}
      style={{borderColor:colors[voice.name]}}>
      <header><b style={{color:colors[voice.name]}}>{voice.name}</b>
        <small>#{voice.id} · {new Date(voice.at).toLocaleTimeString()}</small></header>
      {streaming ? <SpokenWords key={voice.id} line={voice}/> : <div>{voice.text}</div>}
      <small>{!voice.heardBy ? "Listener data unavailable" : voice.heardBy.length
        ? "Heard by " + voice.heardBy.join(", ") : "No confirmed direct listeners"}</small>
    </div>}
  </>;
}

function Entry({line, locate}: {line:Receipt; locate?:()=>void}) {
  return <li>
    <header><b style={{color:colors[line.name]}}>{line.name}</b>
      <time dateTime={line.at}>{new Date(line.at).toLocaleTimeString()}</time>
      <small>#{line.id}</small>
    </header>
    <div>{line.text}</div>
    {locate && line.kind===speech && <button className="harbor-locate" onClick={locate}
      aria-label={"Replay remark "+line.id}>Show on map</button>}
  </li>;
}

function Ledger({id, latest, jump}:{id:string;latest:number;jump:(n:number)=>void}) {
  const [query,setQuery]=useState("");
  const [before,setBefore]=useState<number[]>([]);
  const [results,setResults]=useState<LedgerPage>();
  const [failure,setFailure]=useState(false);
  const cursor=before.at(-1) ?? 0;
  const refresh=cursor ? 0 : latest;
  useEffect(()=>{
    const abort=new AbortController();
    const timer=window.setTimeout(()=>{
      searchLantern(id,query,cursor,abort.signal).then(page=>{
        if (!abort.signal.aborted) { setResults(page); setFailure(false); }
      }).catch(()=>{ if (!abort.signal.aborted) setFailure(true); });
    },180);
    return ()=>{window.clearTimeout(timer); abort.abort();};
  },[id,query,cursor,refresh]);
  return <>
    <input aria-label="Search transcript" placeholder="Search a name, place or phrase…" type="search"
      value={query} maxLength={160} onChange={e=>{setQuery(e.target.value);setBefore([]);setResults(undefined);}} />
    {failure ? <p role="alert">Transcript unavailable. Retry the search.</p> : !results ?
      <p role="status">Searching…</p> : <>
        <div className="harbor-tools">
          <button disabled={!cursor} onClick={()=>setBefore(before.slice(0,-1))}>Newer</button>
          <button disabled={!results.more} onClick={()=>setBefore([...before,results.items.at(-1)!.n])}>Older</button>
        </div>
        {!results.items.length && <p>No matching entries.</p>}
        <ol className="harbor-log" aria-label="Transcript results" tabIndex={0}>
          {results.items.map(item=><Entry key={item.id} line={item}/>)}
        </ol>
        {results.items.length>0 && <button onClick={()=>jump(results.items[0].n)}>Replay from top result</button>}
      </>}
  </>;
}

function Context({table}:{table:LanternState}) {
  const memory=table.memory;
  const recent=table.feed?.slice(-(memory?.recent || 12)).reverse() ?? [];
  return <div className="harbor-notes" tabIndex={0}>
    <h3>Right now</h3>
    <p>{table.status}</p>
    <p>{recent.length} recent entries · {Math.max(0,(table.entries??0)-recent.length)} filed in notes</p>
    {!!recent.length && <ol className="harbor-log">{recent.slice(0,3).map(r=><Entry key={r.id} line={r}/>)}</ol>}
    <h3>Earlier in the session</h3>
    {!memory?.notes.length && <p>Notes appear as older events leave the current window.</p>}
    {memory?.notes.map(note=><article key={note.first}>
      <b>{note.phase} · #{note.first}–{note.last}</b>
      <p>{note.counts}</p>
      {note.highlights.map(h=><p key={h}>{h}</p>)}
    </article>)}
    <p>Open Ledger for original lines and older notes. Characters only recall speech they heard or spoke.</p>
    {recent.length>3 && <details><summary>Other recent entries</summary>
      <ol className="harbor-log">{recent.slice(3).map(r=><Entry key={r.id} line={r}/>)}</ol>
    </details>}
  </div>;
}

export function LanternBoard({table,offline}:{table:LanternState;offline:string}) {
  const [expanded,setExpanded]=useState(false);
  const [focus,setFocus]=useState("party");
  const [chat,setChat]=useState(true);
  const [mode,setMode]=useState<Mode>("Live");
  const [source,setSource]=useState(table.id!);
  const [page,setPage]=useState<Replay>();
  const [position,setPosition]=useState(0);
  const [playing,setPlaying]=useState(false);
  const [fault,setFault]=useState("");
  const dialog=useRef<HTMLDialogElement>(null);
  const current=mode==="Replay" && page?.id===source ? page : undefined;
  const frame=current?.events.find(r=>r.n===position);
  const fetching=mode==="Replay" && (!current || (!!position && !frame));
  const total=current?.total ?? 0;
  useEffect(()=>{
    if (!expanded) return;
    const node=dialog.current!;
    const title=document.title;
    document.title="The Last Lantern · TableTop DM";
    node.showModal();
    return ()=>{node.close();document.title=title;};
  },[expanded]);
  useEffect(()=>{
    if (!fetching) return;
    const abort=new AbortController();
    replayLantern(source,position,abort.signal).then(data=>{
      if(!abort.signal.aborted) { setPage(data);setFault(""); }
    }).catch(()=>{if (!abort.signal.aborted) { setFault("Could not load this replay.");setPlaying(false); }});
    return ()=>abort.abort();
  },[fetching,position,source]);
  useEffect(()=>{
    if (!playing || fetching || !total) return;
    const timer=window.setTimeout(()=>{
      setPosition(p=>Math.min(total,p+1));
      if(position+1>=total) setPlaying(false);
    },950);
    return ()=>window.clearTimeout(timer);
  },[playing,fetching,total,position]);
  function switchMode(next:Mode, start=0) {
    setMode(next); setPlaying(false); setPosition(start); setFault("");setPage(undefined);
    if(next==="Live" || next==="Context") setSource(table.id!);
  }
  const history=mode==="Replay";
  const roster=history ? frame?.roster ?? (position===0 ? current?.opening : undefined) : table.roster;
  const lines=history ? current?.events.filter(e=>e.n<=position) ?? [] : table.feed ?? [];
  const live=table.speech_turns && mode==="Live" && chat && !offline && table.running;
  const speaking=useLiveSpeech(live ? table.session ?? table.id ?? "" : "",lines);
  const voice=speaking ?? (chat && (mode==="Live" || history)
    ? lines.slice(-4).reverse().find(e=>e.kind===speech) : undefined);
  const phase=history ? frame?.phase ?? "Opening" : table.phase;
  const archives=table.archives??[];
  const board=<div className="harbor-board">
    <header className="harbor-top">
      <div><h3>The Last Lantern</h3><span>{history?"Replay":offline?"Offline":table.running?"Live":table.phase==="Completed"?"Ended":"At rest"} · {phase}</span></div>
      <nav aria-label="Session views">
        {([["Live",Radio],["Context",BookOpen],["Ledger",ScrollText],["Replay",History]] as const).map(([label,Icon])=>
          <button key={label} aria-pressed={mode===label} onClick={()=>switchMode(label)}><Icon size={15} aria-hidden/>{label}</button>)}
      </nav>
      <button aria-label={expanded?"Exit full screen":"Expand map"} onClick={()=>setExpanded(!expanded)}>
        {expanded?<Minimize2 size={17}/>:<Expand size={17}/>} {expanded?"Exit":"Expand map"}</button>
    </header>
    {offline && <p role="alert">Updates interrupted. Retrying.</p>}
    {!!archives.length && (history || mode==="Ledger") && <label>Transcript
      <select aria-label="Table archive" value={source} onChange={e=>{setSource(e.target.value);switchMode(mode);}}>
        <option value={table.id}>This table</option>
        {archives.map(a=><option key={a.id} value={a.id}>{new Date(a.created).toLocaleString()} · {a.phase} · {a.entries} entries</option>)}
      </select></label>}
    <div className="harbor-layout">
      <div className="harbor-left">
        <div className="harbor-chart">
          {roster?.length ? <Chart sites={current?.sites ?? table.sites!} roster={roster} lines={lines} focus={focus} voice={voice} streaming={!!speaking}/> :
            <p role="status">{fault || (history?"Loading replay…":"Waiting for the six travellers…")}</p>}
        </div>
        <div className="harbor-tools">
          <button aria-pressed={focus==="party"} onClick={()=>setFocus("party")}>Follow party</button>
          <button aria-pressed={focus==="district"} onClick={()=>setFocus("district")}>Whole district</button>
          {(mode==="Live" || history) && <button aria-pressed={chat} onClick={()=>setChat(!chat)}
            title="Lines connect the speaker to confirmed direct listeners when the words were spoken.">
            <MessagesSquare size={15} aria-hidden/>Chat map</button>}
          <span>{history ? frame ? "#"+frame.id+" · "+frame.name : "Opening positions" : table.status}</span>
        </div>
        {history && <div className="harbor-scrub">
          <button disabled={!total||fetching} aria-label={playing?"Pause replay":"Play replay"} onClick={()=>{
            if(position===total) setPosition(0);
            setPlaying(!playing);
          }}>{playing?<Pause size={16}/>:<Play size={16}/>}</button>
          <input aria-label="Replay position" type="range" min={0} max={total} value={position}
            onChange={e=>{setPlaying(false);setPosition(Number(e.target.value));}}/>
          <span>{position} / {total}</span>
        </div>}
        <div role="group" aria-label="Company roster" className="harbor-roster">
          {roster?.map(hero=><button key={hero.name} onClick={()=>setFocus(focus===hero.name?"party":hero.name)}
            aria-pressed={focus===hero.name} style={{borderLeftColor: colors[hero.name]}}>
            <strong style={{color:colors[hero.name]}}>{hero.name}</strong>
            <small>{hero.hp} HP · ({hero.x}, {hero.y})</small>
          </button>)}
        </div>
      </div>
      <aside className="harbor-side">
        {mode==="Ledger"? <Ledger key={source} id={source} latest={source===table.id?table.entries??0:0}
          jump={n=>switchMode("Replay",n)}/> : mode==="Context"? <Context table={table}/> : <>
          <div className="harbor-cap">{history?"Recorded actions":"Session feed"} <small>{history?position:table.entries??lines.length} entries</small></div>
          {history && <small>Playback only · live play is unaffected</small>}
          {lines.length ? <ol className="harbor-log" aria-label="Session feed" tabIndex={0}>
            {lines.slice(-60).reverse().map((r,i)=><Entry key={r.id} line={r} locate={()=>{
              setChat(true);setFocus("party");
              switchMode("Replay",(history ? position : table.entries??lines.length)-i);
            }}/>)}
          </ol> : <p>{history ? "Play or drag the timeline to see a recorded move." : "Waiting for the first committed action."}</p>}
        </>}
      </aside>
    </div>
  </div>;
  return expanded ? <dialog ref={dialog} className="harbor-full" onCancel={()=>setExpanded(false)}
    aria-label="Last Lantern spectator">{board}</dialog> : board;
}
