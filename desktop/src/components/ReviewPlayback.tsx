import {useLayoutEffect,useRef,useState} from 'react'
import {attachPlayback,initialPlayback,clockTime} from '../reviewPlayback'
import type {PlaybackTarget} from '../reviewPlayback'
export function ReviewPlayback({target,label,hasArtifacts}:{target:PlaybackTarget|null;label:string;hasArtifacts:boolean}) {
 const video=useRef<HTMLVideoElement>(null)
 const controls=useRef<ReturnType<typeof attachPlayback>|null>(null)
 const [state,setState]=useState(initialPlayback)
 useLayoutEffect(()=>{
  if(!video.current||!target)return
  const player=attachPlayback(video.current,target,setState);controls.current=player
  return()=>{controls.current=null;player.dispose()}
 },[target?.key])
 const enabled=!!target&&state.phase==='ready'&&state.duration>0
 const status=!target?(hasArtifacts?'Select a video':'No generated videos'):state.phase==='authorizing'?'Authorizing video…':state.phase==='loading'?'Loading video…':state.message
 return <>
  <section className="viewer-panel" aria-label="Review video player">
   <div className="panel-heading"><span>Clip viewer</span></div>
   <div className="review-video-stage" tabIndex={0} role="group"
    aria-label="Video viewer. Space to play or pause; left and right to seek five seconds; up and down to adjust volume; M to mute."
    aria-keyshortcuts="Space ArrowLeft ArrowRight ArrowUp ArrowDown M"
    onClick={e=>e.currentTarget.focus()} onKeyDown={e=>controls.current?.keydown({...e, isComposing:e.nativeEvent.isComposing, preventDefault:()=>e.preventDefault()})}>
    {target&&<video ref={video} preload="metadata" playsInline aria-label={label} />}
    {status&&<p className="player-message" role={state.phase==='error'?'alert':'status'}>{status}</p>}
   </div>
   <div className="viewer-controls playback-controls">
    <button disabled={!enabled} onClick={()=>void controls.current?.toggle()} aria-label={state.ended?'Replay video':state.playing?'Pause video':'Play video'}>{state.ended?'Replay':state.playing?'Pause':'Play'}</button>
    <span className="technical">{target&&state.duration?`${clockTime(state.time)} / ${clockTime(state.duration)}`:'--:-- / --:--'}</span>
    <button disabled={!enabled} onClick={()=>controls.current?.mute()} aria-pressed={state.muted} aria-label={state.muted?'Unmute video':'Mute video'}>{state.muted?'Unmute':'Mute'}</button>
    <label className="volume-control">Volume<input aria-label="Video volume" type="range" min="0" max="1" step="0.05" value={state.volume} disabled={!enabled} onChange={e=>controls.current?.volume(Number(e.target.value))}/></label>
   </div>
  </section>
  <section className="review-timeline"><div className="panel-heading"><span>Timeline</span><span className="technical">{state.seeking?'Seeking…':''}</span></div>
   <div className="playback-timeline"><input aria-label="Video playback position" aria-valuetext={`${clockTime(state.time)} of ${clockTime(state.duration)}`} type="range" min="0" max={state.duration||1} step="0.01" value={state.time} disabled={!enabled} onChange={e=>controls.current?.seek(Number(e.target.value))}/><div className="technical"><span>0:00</span><span>{state.duration?clockTime(state.duration):'--:--'}</span></div></div>
  </section>
 </>
}
