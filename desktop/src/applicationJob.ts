import { useEffect, useState, useSyncExternalStore } from 'react'
import { cancelDiagnosticJob, getDiagnosticJob, newerJobState, parseJobSnapshot, startDiagnosticJob, watchDiagnosticJob } from './runtime.ts'
import type { JobSnapshot } from './runtime.ts'
import { startProcessing } from './processing.ts'
import type { ExportMode } from './processing.ts'
import { getPlayableArtifacts } from './review.ts'

interface State { job: JobSnapshot | null; selectedPath: string | null; pending: boolean; error: string }
const defaults = { watch: watchDiagnosticJob, get: getDiagnosticJob, start: startProcessing, diagnostic: startDiagnosticJob, cancel: cancelDiagnosticJob }
export function createApplicationJob(deps = defaults) {
 let state: State = { job:null, selectedPath:null, pending:false, error:'' }
 const listeners = new Set<() => void>()
 const publish = (next:State) => { state=next; listeners.forEach(fn=>fn()) }
 const fail = (e:unknown) => publish({...state,error:e && typeof e==='object' && 'message' in e ? String(e.message) : String(e)})
 const accept = (value:JobSnapshot) => {
  const next=parseJobSnapshot(value)
  if (newerJobState(state.job,next)===state.job) return
  const previous=getPlayableArtifacts(state.job).find(a=>a.path===state.selectedPath)
  const retained=next.jobId===state.job?.jobId && previous && getPlayableArtifacts(next).some(a=>a.path===previous.path && a.sha256===previous.sha256)
  publish({...state,job:next,selectedPath:retained?state.selectedPath:null})
 }
 const reconcile = async () => { try { const next=await deps.get(); if(next)accept(next) } catch { /* Preserve the original command error if reconciliation also fails. */ } }
 return {
  getSnapshot:()=>state,
  subscribe:(fn:()=>void)=>{listeners.add(fn);return()=>{listeners.delete(fn)}},
  select:(path:string)=>{if(getPlayableArtifacts(state.job).some(a=>a.path===path))publish({...state,selectedPath:path})},
  connect:(focus:Pick<Window,'addEventListener'|'removeEventListener'>)=>{
   let live=true; let stop:(()=>void)|undefined
   const update=(s:JobSnapshot)=>{if(live)accept(s)}
   const failure=(e:unknown)=>{if(live)fail(e)}
   // Existing watcher subscribes before retrieving the initial native snapshot.
   void deps.watch(update,failure).then(clean=>{if(live)stop=clean;else clean()}).catch(failure)
   const refresh=()=>{void deps.get().then(s=>{if(live&&s)accept(s)}).catch(failure)}
   focus.addEventListener('focus',refresh)
   return()=>{live=false;stop?.();focus.removeEventListener('focus',refresh)}
  },
  run:async (command:'processing'|'diagnostic'|'cancel',mode:ExportMode='both')=>{
   if(state.pending)return
   publish({...state,pending:true,error:''})
   try {
    const next=command==='processing'?await deps.start(mode):command==='diagnostic'?await deps.diagnostic():state.job?.jobId?await deps.cancel(state.job.jobId):null
    if(next)accept(next)
   } catch(e) { fail(e); await reconcile() }
   finally { publish({...state,pending:false}) }
  },
 }
}
export function useApplicationJob() {
 const [controller]=useState(()=>createApplicationJob())
 const state=useSyncExternalStore(controller.subscribe,controller.getSnapshot)
 useEffect(()=>controller.connect(window),[controller])
 return { ...state, run:controller.run, select:controller.select }
}
export type ApplicationJob = ReturnType<typeof useApplicationJob>
