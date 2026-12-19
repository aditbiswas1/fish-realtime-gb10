import {useEffect,useRef} from 'react'

export function Orb({level}:{level:{current:number}}){
  const ref=useRef<HTMLCanvasElement>(null)
  useEffect(()=>{
    const canvas=ref.current!, c=canvas.getContext('2d')!
    const slow=matchMedia('(prefers-reduced-motion: reduce)').matches
    let frame=0, prev=0, energy=0
    function draw(ms:number){
      frame=requestAnimationFrame(draw)
      if(ms-prev<(slow?100:32)) return
      prev=ms
      energy+=.2*(Math.min(1,level.current*3)-energy)
      const t=slow?1:ms*.00048
      c.setTransform(2,0,0,2,400,400)
      c.clearRect(-200,-200,400,400)
      c.rotate(-.37+.15*Math.sin(t*.3))
      c.globalCompositeOperation='lighter'
      // Nested wave ribbons on a sphere. Fade the back and brighten the folds.
      for(let j=0;j<158;j++){
        const z=j/157*2-1, a=Math.sqrt(1-z*z)
        c.beginPath()
        for(let i=0;i<=200;i++){
          const u=i*.031416, x=a*Math.cos(u), d=a*Math.sin(u)
          const bend=Math.sin(3.5*x+2*z+t)+.45*Math.cos(4*d-2*t+z*3)
          const r=132+9*bend+energy*(9+6*Math.sin(6*u+t*11+z*5))
          const rot=bend*.42+.62*Math.sin(t*.6)
          const y=z*Math.cos(rot)-d*Math.sin(rot)
          c.lineTo(r*x,r*y)
        }
        const alpha=.12+.39*Math.pow(Math.abs(z),2)+.16*Math.pow(Math.sin(z*4+t),6)
        c.strokeStyle=z<-.28?'rgba(73,173,255,'+alpha+')':z>.36?'rgba(62,249,184,'+alpha+')':'rgba(39,225,238,'+alpha+')'
        c.lineWidth=.63
        c.stroke()
      }
    }
    draw(101)
    return ()=>cancelAnimationFrame(frame)
  },[level])
  return <div className="orb"><canvas aria-hidden width="800" height="800" ref={ref}/></div>
}
