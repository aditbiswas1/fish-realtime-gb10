import {loadQuestions,questions} from './sample'
import worklet from './worklet.js?url&no-inline'

export type Options = {mic:string, prompt:string, voice?:string, interruptByVoice:boolean, thinking:boolean, sample:boolean}
export type Phase = 'Connecting'|'Listening'|'Hearing you'|'Thinking'|'Speaking'|'Sample caller'
export type Callbacks = {
  caller:(text:string,turn:number)=>void, complete:()=>void,
  phase:(s:Phase)=>void, message:(text:string,tool?:boolean)=>void,
  error:(s:string)=>void, level:(value:number)=>void, latency:(ms:number)=>void
}
function encode(data:Uint8Array) {
  let raw=''
  for(let i=0;i<data.length;i+=8192) raw+=String.fromCharCode(...data.subarray(i,i+8192))
  return btoa(raw)
}

export class Call {
  private ctx?:AudioContext
  private stream?:MediaStream
  private socket?:WebSocket
  private node?:AudioWorkletNode
  private closed=false
  private init=false
  private lastStop=0
  private timer=0
  private speaking=false
  private replying=false
  private muted=false
  private echoTail=0
  private cancelled=false
  private clips:Float32Array[]=[]
  private turn=0
  private sampleAnswered=false
  private quietFrames=0
  constructor(private opts:Options, private cb:Callbacks){}
  private nextQuestion(){
    if(this.closed) return
    clearTimeout(this.timer)
    this.sampleAnswered=false
    this.quietFrames=0
    if(this.turn===this.clips.length) return this.cb.complete()
    const caller=this.clips[this.turn]
    this.cb.caller(questions[this.turn].text,++this.turn)
    this.cb.phase('Sample caller')
    this.node!.port.postMessage({caller},[caller.buffer])
    this.timer=window.setTimeout(()=>this.fail('The sample timed out waiting for a reply. Try again.'),90000)
  }
  mute(value:boolean){
    this.muted=value
    this.stream?.getAudioTracks().forEach(t=>t.enabled=!value)
  }
  setVoiceInterruptions(enabled:boolean){
    this.opts.interruptByVoice=enabled
    if(enabled) this.echoTail=0
  }
  stopReply(){
    if(this.socket?.readyState!==WebSocket.OPEN) return
    this.cancelled=true
    this.node?.port.postMessage('clear')
    this.send({type:'response.cancel'})
    this.speaking=false
    this.replying=false
    this.lastStop=0
    this.cb.phase('Listening')
  }
  end(){
    if(this.closed) return
    this.closed=true
    clearTimeout(this.timer)
    this.stream?.getTracks().forEach(t=>t.stop())
    this.socket?.close()
    this.node?.disconnect()
    void this.ctx?.close()
  }
  private fail(text:string) {
    if(this.closed) return
    this.end()
    this.cb.error(text)
  }
  async start(){
    try {
      if(!this.opts.sample && !navigator.mediaDevices?.getUserMedia) throw Error('Open this page on localhost or HTTPS to use your microphone.')
      const ctx=this.ctx=new AudioContext({sampleRate:24000,latencyHint:'interactive'})
      await ctx.resume()
      await ctx.audioWorklet.addModule(worklet)
      if(this.closed) return
      const node=this.node=new AudioWorkletNode(ctx,'duplex',{outputChannelCount:[1]})
      if(this.opts.sample){
        this.clips=await loadQuestions(ctx)
        if(this.closed) return
      }else{
        const stream=await navigator.mediaDevices.getUserMedia({audio:{deviceId:this.opts.mic?{exact:this.opts.mic}:undefined,
          echoCancellation:true, noiseSuppression:true, autoGainControl:true, channelCount:1}})
        if(this.closed){stream.getTracks().forEach(t=>t.stop());return}
        this.stream=stream
        this.mute(this.muted)
        stream.getTracks()[0].onended=()=>this.fail('Microphone disconnected.')
        ctx.createMediaStreamSource(stream).connect(node)
      }
      node.connect(ctx.destination)
      const ws=this.socket=new WebSocket((location.protocol==='https:'?'wss://':'ws://')+location.host+'/v1/realtime')
      this.timer=window.setTimeout(()=>this.fail('Connection timed out. Check the voice services.'),30000)
      ws.onclose=()=>this.fail('The voice session closed. Start another call to reconnect.')
      ws.onmessage=e=>this.receive(JSON.parse(e.data))
      node.port.onmessage=({data:{pcm,peak,playing,callerPlaying}})=>{
        if(this.closed || !this.init || ws.readyState!==WebSocket.OPEN) return
        if(ws.bufferedAmount>240000) return this.fail('Network is too slow for voice. Please reconnect.')
        this.cb.level(peak)
        // Suppress speaker pickup without pausing the server's microphone clock.
        // The output can outlast response.done. Include a short acoustic tail.
        if(!this.opts.sample && !this.opts.interruptByVoice){
          if(this.speaking || playing) this.echoTail=5
          if(this.echoTail>0){
            pcm.fill(0)
            if(!playing && !this.speaking) this.echoTail--
          }
        }
        if(!playing && this.speaking && !this.replying){this.speaking=false; this.cb.phase('Listening')}
        this.send({type:'input_audio_buffer.append',audio:encode(new Uint8Array(pcm.buffer))})
        // Wait for both the server and the actual speaker queue, then leave a
        // 480 ms conversational pause. Silence keeps the AI's audio clock moving.
        if(this.sampleAnswered){
          this.quietFrames=playing || callerPlaying || this.replying ? 0 : this.quietFrames+1
          if(this.quietFrames>=12) this.nextQuestion()
        }
      }
    } catch(e){this.fail(e instanceof Error?e.message:'Could not start the microphone.')}
  }
  setThinking(enabled:boolean){
    this.opts.thinking=enabled
    if(this.socket?.readyState===WebSocket.OPEN)
      this.send({type:'session.update',session:{enable_thinking:enabled}})
  }
  private send(msg:object){this.socket?.send(JSON.stringify(msg))}
  private receive(e:any){
    if(this.closed) return
    // Drop in-flight frames from a manually stopped response.
    if(e.type==='input_audio_buffer.speech_started') this.cancelled=false
    if(this.cancelled && e.type.startsWith('response.')) return
    const phase=this.cb.phase
    switch(e.type){
      case 'session.created':
        this.send({type:'session.update',session:{type:'realtime',instructions:this.opts.prompt,voice:this.opts.voice,
          enable_thinking:this.opts.thinking,
          tools:[{type:'function',name:'local_time',description:'Get the current date, time and timezone on the caller’s device.',
            parameters:{type:'object',properties:{},additionalProperties:false}}]}})
        break
      case 'session.updated':
        if(this.init) break
        clearTimeout(this.timer); this.init=true
        if(this.opts.sample) this.nextQuestion()
        else phase('Listening')
        break
      case 'input_audio_buffer.speech_started':
        this.node?.port.postMessage('clear');this.speaking=false;this.replying=false;this.lastStop=0;phase(this.opts.sample?'Sample caller':'Hearing you');break
      case 'input_audio_buffer.speech_stopped':
        this.lastStop=performance.now();phase('Thinking');break
      case 'response.created': this.sampleAnswered=false;this.quietFrames=0;this.replying=true;break
      case 'response.output_audio.delta': {
        if(!e.delta) break
        const buf=Uint8Array.from(atob(e.delta),s=>s.charCodeAt(0)).buffer
        this.node?.port.postMessage(new Int16Array(buf),[buf])
        if(this.lastStop){this.cb.latency(performance.now()-this.lastStop);this.lastStop=0}
        this.speaking=true;phase('Speaking');break
      }
      case 'response.output_audio_transcript.delta': this.cb.message(e.delta); break
      case 'response.function_call_arguments.done': {
        const time=new Date().toLocaleString(undefined,{timeZoneName:'short'})
        const result=e.name==='local_time'?{time}:{error:'Unknown tool'}
        this.cb.message(e.name==='local_time'?'Local clock · '+time:'Unsupported tool',true)
        this.send({type:'conversation.item.create',item:{type:'function_call_output',call_id:e.call_id,output:JSON.stringify(result)}})
        break
      }
      case 'response.done':
        this.replying=false
        if(e.response?.status==='failed') return this.fail('Reply failed. Check the model logs.')
        if(this.opts.sample && e.response?.status==='completed' && this.speaking &&
           !e.response.output?.some((item:{type:string})=>item.type==='function_call')){
          this.sampleAnswered=true
        }
        if(!this.speaking && e.response?.status!=='cancelled') phase('Listening')
        break
      case 'error': this.fail(e.error.message);break
    }
  }
}
