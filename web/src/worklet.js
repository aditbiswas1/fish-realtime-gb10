// AudioContext runs at 24 kHz. Keep sending frames in silence for Fish's session clock.
class Duplex extends AudioWorkletProcessor {
  constructor() {
    super()
    this.packet = new Int16Array(960)
    this.pos = 0
    this.outputPeak = 0
    this.caller = null
    this.clear()
    this.port.onmessage = ({data}) => {
      if (data === 'clear') return this.clear()
      // The sample is both audible and the sole input to the call. A reply
      // only clears the assistant queue, never the caller's remaining words.
      if (data.caller) {
        this.caller = data.caller
        this.cursor = 0
        return
      }
      if (!data.length) return
      // Leave 100 ms for Wi-Fi and main-thread jitter. Silence still goes
      // upstream on schedule, and clear discards even the initial reserve.
      if (!this.queue.length) this.delay = Math.round(sampleRate * 0.1)
      this.queue.push(data)
    }
  }
  clear() { this.queue = []; this.offset = 0; this.delay = 0 }
  process(inputs, outputs) {
    const mic = inputs[0]?.[0]
    const out = outputs[0][0]
    let peak = 0
    for (let i=0; i<out.length; i++) {
      if (this.delay > 0) this.delay--
      else if (this.queue.length) {
        const pcm = this.queue[0]
        out[i] = pcm[this.offset++] / 32768
        if (this.offset === pcm.length) {this.queue.shift(); this.offset = 0}
      }
      let x = Math.max(-1, Math.min(1, mic?.[i] || 0))
      if (this.caller) {
        x = this.caller[this.cursor++]
        out[i] += x
        if (this.cursor === this.caller.length) this.caller = null
      }
      this.outputPeak = Math.max(this.outputPeak, Math.abs(out[i]))
      peak = Math.max(peak, Math.abs(x), this.outputPeak)
      this.packet[this.pos++] = x * 32767
      if (this.pos === this.packet.length) {
        this.port.postMessage({pcm:this.packet, peak, outputPeak:this.outputPeak, playing:!!this.queue.length, callerPlaying:!!this.caller}, [this.packet.buffer])
        this.packet = new Int16Array(960)
        this.pos = 0
        this.outputPeak = 0
      }
    }
    return true
  }
}
registerProcessor('duplex', Duplex)
