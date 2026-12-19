import React,{useState,useEffect,useRef} from 'react'
import {createRoot} from 'react-dom/client'
import {Play, Square, AudioLines, SlidersHorizontal, MessageSquareText, Mic, MicOff, PhoneOff, X, Clock, Trash2, Activity, Check, Radio, CircleAlert} from 'lucide-react'
import '@fontsource-variable/manrope'
import './style.css'
import {Call,type Phase} from './audio'
import {questions} from './sample'
import {Orb} from './orb'

type Line={text:string,tool:boolean,caller?:boolean,time:string}
type Catalog={default:string, voices:{id:string,name:string}[]}
const defaultPrompt='You are a helpful voice assistant. Use one short, conversational sentence at a time. Use local_time when asked for the current date or time.'
function App(){
  const [phase,setPhase]=useState<Phase|'Idle'>('Idle'), [muted,setMuted]=useState(false)
  const [caption,setCaption]=useState('')
  const [sampleTurn,setSampleTurn]=useState(0),[finished,setFinished]=useState(false)
  const [ready,setReady]=useState<Record<string,boolean>>({})
  const [thinking,setThinking]=useState(()=>localStorage.getItem('fish-voice-thinking')==='yes')
  const [interruptByVoice,setInterruptByVoice]=useState(localStorage.getItem('fish-voice-interrupt')!=='no')
  const [panel,setPanel]=useState(''),[error,setError]=useState('')
  const [prompt,setPrompt]=useState(defaultPrompt),[mic,setMic]=useState('')
  const [devices,setDevices]=useState<MediaDeviceInfo[]>([])
  const [lines,setLines]=useState<Line[]>(()=>JSON.parse(localStorage.getItem('fish-lines')||'[]'))
  const [keep,setKeep]=useState(localStorage.getItem('fish-keep')==='yes')
  const [catalog,setCatalog]=useState<Catalog>()
  const [choice,setVoice]=useState(()=>new URLSearchParams(location.search).get('voice')||'')
  const voice=catalog?.voices.some(v=>v.id===choice)?choice:catalog?.default
  const [elapsed,setElapsed]=useState(0),[latency,setLatency]=useState(0)
  const level=useRef(0),call=useRef<Call|null>(null),dialog=useRef<HTMLDialogElement>(null)
  const speaker=catalog?.voices.find(v=>v.id===voice)?.name || "Loading…"
  const active=phase!=='Idle', online=!!voice && ready.atd && ready.thinker && ready.phonon
  const demo=active && sampleTurn>0
  const live=active&&phase!=='Connecting'
  useEffect(()=>{
    const refresh=()=>{
      fetch('/api/voices').then(r=>r.ok?r.json():null).then(data=>{if(data)setCatalog(data)}).catch(()=>{})
      fetch('/api/ready').then(r=>r.json()).then(setReady).catch(()=>setReady({}))
    }
    refresh()
    const timer=setInterval(refresh,8000)
    const hang=()=>{call.current?.end();call.current=null;setPhase('Idle')}
    window.addEventListener('pagehide',hang)
    return ()=>{clearInterval(timer);hang();window.removeEventListener('pagehide',hang)}
  },[])
  useEffect(()=>{
    if(!live)return
    const start=Date.now()
    const timer=setInterval(()=>setElapsed(Math.floor((Date.now()-start)/1000)),1000)
    return ()=>clearInterval(timer)
  },[live])
  useEffect(()=>{
    if(panel)dialog.current?.showModal()
    else dialog.current?.close()
    if(panel==='Settings')navigator.mediaDevices?.enumerateDevices().then(list=>setDevices(list.filter(d=>d.kind==='audioinput'))).catch(()=>{})
  },[panel])
  useEffect(()=>{
    localStorage.setItem('fish-keep',keep?'yes':'no')
    if(keep)localStorage.setItem('fish-lines',JSON.stringify(lines))
    else localStorage.removeItem('fish-lines')
  },[keep,lines])
  function end(){
    call.current?.end();call.current=null
    setPhase('Idle');setMuted(false);level.current=0
  }
  function start(sample=false){
    function addLine(text:string,tool=false,caller=false){
      setCaption(text)
      const time=new Date().toLocaleTimeString([],{hour:'2-digit',minute:'2-digit'})
      setLines(history=>{
        const last=history.at(-1)
        // Show each spoken phrase live and keep the full answer together in the transcript.
        if(sample && !tool && !caller && last && !last.caller && !last.tool){
          return [...history.slice(0,-1),{...last,text:last.text.trimEnd()+' '+text.trimStart()}]
        }
        return [...history.slice(-199),{text,tool,caller,time}]
      })
    }
    setSampleTurn(sample?1:0);setFinished(false);setCaption('')
    if(!keep)setLines([])
    setError('');setLatency(0);setElapsed(0);setPhase('Connecting')
    call.current=new Call({sample,mic,interruptByVoice,thinking,voice,prompt:(prompt.trim()||defaultPrompt)+' Speak only English. Write numbers and dates as spoken words.'},{
      phase:setPhase,latency:setLatency,level:v=>level.current=v,
      message:addLine,
      caller:(text,turn)=>{setSampleTurn(turn);addLine(text,false,true)},
      complete:()=>{end();setFinished(true)},
      error:msg=>{setError(msg);end()}
    })
    void call.current.start()
  }
  const clock=[Math.floor(elapsed/60),elapsed%60].map(x=>String(x).padStart(2,'0')).join(':')
  return <main>
    <header><div className="brand"><AudioLines size={27} strokeWidth={2.5}/>Fish Voice</div>
      <div className="actions">
        <button title="Transcript" aria-label="Transcript" onClick={()=>setPanel('Transcript')}><MessageSquareText/></button>
        <button title="Settings" aria-label="Settings" onClick={()=>setPanel('Settings')}><SlidersHorizontal/></button>
      </div>
    </header>
    <section className="stage">
      <button className="badge" onClick={()=>setPanel('Services')}><i className={online?'green':''}/>
        Realtime1-Mini <span>·</span> {online?'Local':Object.keys(ready).length?'Starting':'Offline'}</button>
      <Orb level={level}/>
      <h1 aria-live="polite">{active?(demo&&phase==='Listening'?'Sample playing':muted&&phase==='Listening'?'Muted':phase):finished?'Sample complete':online?'Ready to talk':'Warming up'}</h1>
      <div className="subtitle">{active?(live?clock+'  ·  '+(demo?'Turn '+sampleTurn+' of '+questions.length+'  ·  Mic off':muted?'Microphone off':interruptByVoice?'You can interrupt anytime':phase==='Speaking'?'Mic pauses during replies':'Voice interruptions off'):'Connecting to your Spark…'):
        finished?'Open the transcript to review both sides.':online?'Talk live or play a sample without your mic.':'Waiting for the local voice services.'}</div>
      <div className="captions" aria-live="polite">{error?<span className="error"><CircleAlert/>{error}</span>: live?caption:''}</div>
      <div className="controls">
        {!demo&&(phase==='Speaking'||phase==='Thinking')&&
          <button className="stop-reply" onClick={()=>call.current?.stopReply()}>Stop reply</button>}
        {!active?<><button className="start" disabled={!online} onClick={()=>start()}><Mic/>Start call</button>
          <button className="sample" disabled={!online} onClick={()=>start(true)}><Play/>{finished?'Play again':'Play sample'}</button></>:
          demo?<button className="end" onClick={end}><Square/>Stop sample</button>:
          <><button className={muted?'muted':''} onClick={()=>{call.current?.mute(!muted);setMuted(!muted)}} aria-label={muted?'Unmute':'Mute'}>{muted?<MicOff/>:<Mic/>}</button>
          <button className="end" onClick={end}><PhoneOff/>End call</button></>}
      </div>
    </section>
    <footer>
      <button onClick={()=>setPanel('Settings')}><Radio/>Phonon · {speaker}</button>
      <button onClick={()=>setPanel('Services')}><Activity/>{latency?(latency/1000).toFixed(2)+' s to audio':'NVIDIA GB10'}</button>
    </footer>
    <dialog ref={dialog} onCancel={()=>setPanel('')} onClick={e=>{if(e.target===dialog.current)setPanel('')}}>
      <article>
        <div className="title"><h2>{panel}</h2><button aria-label="Close" onClick={()=>setPanel('')}><X/></button></div>
        {panel==='Settings'&&<>
          {active&&<p>Device, voice and prompt changes apply to the next call.</p>}
          <label>Microphone<select value={mic} onChange={e=>setMic(e.target.value)}>
            <option value="">System default</option>
            {devices.filter(d=>d.deviceId&&d.deviceId!=='default').map((d,i)=><option key={d.deviceId} value={d.deviceId}>{d.label||'Microphone '+(i+1)}</option>)}
          </select></label>
          <label className="check"><input type="checkbox" checked={interruptByVoice} onChange={e=>{
            const on=e.target.checked
            localStorage.setItem('fish-voice-interrupt',on?'yes':'no')
            setInterruptByVoice(on)
            call.current?.setVoiceInterruptions(on)
          }}/>Allow voice interruptions</label>
          <p>Use headphones to talk over replies. If speaker echo cuts replies short, turn this off and use Stop reply.</p>
          <label className="check"><input type="checkbox" checked={thinking} onChange={e=>{
            const on=e.target.checked
            localStorage.setItem('fish-voice-thinking',on?'yes':'no')
            setThinking(on)
            call.current?.setThinking(on)
          }}/>Enable thinking</label>
          <p>Give the model more time to reason before it speaks. Replies may start later.</p>
          <label>Voice<select value={voice||''} onChange={e=>setVoice(e.target.value)}>
            {catalog?.voices.map(({id,name})=><option key={id} value={id}>{name} · {id==='phonon-tilly'?'British English':id==='phonon-marlowe'?'American English':'English'}</option>)}
          </select></label>
          <p>Gradium Phonon 13.3M runs locally on your Spark. For noncommercial use.</p>
          <label>System prompt<textarea rows={5} value={prompt} onChange={e=>setPrompt(e.target.value)}/></label>
          <button className="link" onClick={()=>setPrompt(defaultPrompt)}>Reset prompt</button>
          <label className="check"><input type="checkbox" checked={keep} onChange={e=>setKeep(e.target.checked)}/>Save the last 200 entries in this browser</label>
          <button className="small" onClick={()=>setPanel('')}><Check/>Done</button>
        </>}
        {panel==='Transcript'&&<>
          <p>Includes assistant replies, tools and sample questions. Your microphone audio is not recorded here.</p>
          {lines.length?lines.slice().reverse().map((l,i)=><div key={i} className="entry"><small>{l.tool?<Clock/>:<AudioLines/>}{l.caller?'Sample caller':l.tool?'Tool':'Fish'} · {l.time}</small>{l.text}</div>):<p>No replies yet.</p>}
          {!!lines.length&&<button className="small" onClick={()=>setLines([])}><Trash2/>Clear transcript</button>}
        </>}
        {panel==='Services'&&<>
          <p>Realtime1-Mini running on a single NVIDIA GB10.</p>
          {Object.entries({atd:'Turn detection',thinker:'Audio reasoning',phonon:'Phonon 13.3M · English'}).map(([k,v])=><div className="row" key={k}><i className={ready[k]?'green':''}/>{v}<span>{ready[k]?'Ready':'Waiting'}</span></div>)}
          <p>First audio is timed from the server’s end-of-turn event to the first audio packet received by this browser.</p>
        </>}
      </article>
    </dialog>
  </main>
}
createRoot(document.getElementById('root')!).render(<App/>)
