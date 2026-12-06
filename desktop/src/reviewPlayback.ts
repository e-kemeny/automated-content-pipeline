import { requestReviewMedia } from './reviewMedia.ts'
import type { ReviewMediaReference } from './reviewMedia.ts'
import { getPlayableArtifacts } from './review.ts'
import type { PlayableArtifact } from './review.ts'
import type { JobSnapshot } from './runtime.ts'
export interface PlaybackTarget { jobId:string; artifactIndex:number; key:string }
export function playbackTarget(job:JobSnapshot|null,selected:PlayableArtifact|null):PlaybackTarget|null {
 if(!job?.jobId || !selected || !getPlayableArtifacts(job).some(a=>a.path===selected.path && a.sha256===selected.sha256))return null
 const artifactIndex=job.processing!.artifacts.findIndex(a=>a.path===selected.path && a.sha256===selected.sha256)
 return {jobId:job.jobId,artifactIndex,key:JSON.stringify([job.jobId,job.revision,artifactIndex,selected.path,selected.sha256])}
}
type RequestMedia=(job:string,index:number)=>Promise<ReviewMediaReference|null>
// Rust replaces a grant on reauthorization. Serialize across player mounts so an
// older in-flight request cannot finish after a newer request for the same file.
export function authorizationQueue(request:RequestMedia=requestReviewMedia) {
 let tail:Promise<unknown>=Promise.resolve()
 return (target:PlaybackTarget,current:()=>boolean)=>{
  const next=tail.then(()=>current()?request(target.jobId,target.artifactIndex):null)
  tail=next.catch(()=>{})
  return next
 }
}
const authorize=authorizationQueue()
export function validDuration(n:number){return Number.isFinite(n)&&n>0?n:0}
export function boundedTime(n:number,duration:number){return Number.isFinite(n)?Math.max(0,Math.min(n,validDuration(duration))):0}
export function clockTime(n:number){if(!Number.isFinite(n)||n<0)return '--:--';const s=Math.floor(n);return `${Math.floor(s/60)}:${String(s%60).padStart(2,'0')}`}
export interface PlaybackState { phase:'authorizing'|'loading'|'ready'|'browser'|'error'; time:number; duration:number; playing:boolean; ended:boolean; seeking:boolean; volume:number; muted:boolean; message:string }
export const initialPlayback:PlaybackState={phase:'authorizing',time:0,duration:0,playing:false,ended:false,seeking:false,volume:1,muted:false,message:''}
type Authorize=ReturnType<typeof authorizationQueue>
export function attachPlayback(video:HTMLVideoElement,target:PlaybackTarget,update:(s:PlaybackState)=>void,request:Authorize=authorize){
 let live=true
 let state={...initialPlayback}
 const publish=(next:Partial<PlaybackState>)=>{if(live){state={...state,...next};update(state)}}
 const fail=(message:string)=>{video.pause();publish({phase:'error',playing:false,message})}
 const sync=()=>publish({time:boundedTime(video.currentTime,video.duration),duration:validDuration(video.duration),playing:!video.paused&&!video.ended,ended:video.ended,seeking:video.seeking,volume:video.volume,muted:video.muted})
 const ready=()=>{sync();if(validDuration(video.duration))publish({phase:'ready',message:''})}
 const mediaError=()=>fail('Video unavailable or unsupported. The file may be missing, changed, or no longer authorized.')
 const listeners:Record<string,()=>void>={loadedmetadata:ready,canplay:ready,durationchange:sync,timeupdate:sync,play:sync,playing:sync,pause:sync,seeking:sync,seeked:sync,volumechange:sync,ended:sync,error:mediaError}
 for(const [event,fn] of Object.entries(listeners))video.addEventListener(event,fn)
 update(state)
 void request(target,()=>live).then(ref=>{
  if(!live)return
  if(!ref){publish({phase:'browser',message:'Video playback requires the desktop application.'});return}
  publish({phase:'loading'});video.src=ref.url;video.load()
 }).catch(e=>{if(live)fail(`Cannot open video. ${e && typeof e==='object' && 'message' in e?String(e.message):'Native media authorization failed.'}`)})
 const controls = {
  toggle:async()=>{
   if(!live||state.phase!=='ready')return
   if(!video.paused){video.pause();return}
   if(video.ended)video.currentTime=0
   try{await video.play()}catch{if(live)fail('Playback could not start. Select the clip again to retry.')}
  },
  seek:(time:number)=>{if(live&&state.phase==='ready'&&Number.isFinite(time)&&validDuration(video.duration))video.currentTime=boundedTime(time,video.duration)},
  volume:(value:number)=>{if(live&&Number.isFinite(value)){video.volume=Math.max(0,Math.min(1,value));if(value>0)video.muted=false}},
  mute:()=>{if(live)video.muted=!video.muted},
  keydown:(event:Pick<KeyboardEvent,'key'|'target'|'currentTarget'|'defaultPrevented'|'altKey'|'ctrlKey'|'metaKey'|'shiftKey'|'isComposing'|'repeat'|'preventDefault'>)=>{
   // Only the focused viewer owns shortcuts, never a descendant control.
   if(!live||state.phase!=='ready'||!validDuration(video.duration)||event.target!==event.currentTarget||event.defaultPrevented||event.altKey||event.ctrlKey||event.metaKey||event.shiftKey||event.isComposing)return
   const key=event.key.toLowerCase()
   if(![' ','arrowleft','arrowright','arrowup','arrowdown','m'].includes(key))return
   event.preventDefault()
   // Holding a toggle key must not repeatedly toggle playback or mute.
   if(event.repeat&&(key===' '||key==='m'))return
   if(key===' ')void controls.toggle()
   else if(key==='m')controls.mute()
   else if(key==='arrowleft')controls.seek(video.currentTime-5)
   else if(key==='arrowright')controls.seek(video.currentTime+5)
   else controls.volume(video.volume+(key==='arrowup'?.1:-.1))
  },
  dispose:()=>{live=false;for(const [event,fn] of Object.entries(listeners))video.removeEventListener(event,fn);video.pause();video.removeAttribute('src');video.load()},
 }
 return controls
}
