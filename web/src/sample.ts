import picnic from './demo/picnic.wav?url'
import soggy from './demo/soggy.wav?url'
import drink from './demo/drink.wav?url'

export const questions = [
  {url:picnic, text:"What's a good sandwich for a picnic by the lake?"},
  {url:soggy, text:'How can I keep it from getting soggy?'},
  {url:drink, text:'What drink would go well with it?'},
]

// Decode to the same sample rate as the live microphone worklet.
export function loadQuestions(ctx:AudioContext) {
  return Promise.all(questions.map(async ({url})=>{
    const response=await fetch(url)
    if(!response.ok) throw Error('Could not load the sample conversation. Refresh and try again.')
    const clip=await ctx.decodeAudioData(await response.arrayBuffer())
    return clip.getChannelData(0).slice()
  }))
}
