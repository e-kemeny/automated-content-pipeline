import { isTauri } from '@tauri-apps/api/core'
import { jobActive } from '../runtime'
import type { ApplicationJob } from '../applicationJob'

export function DiagnosticJob({ visible, controller }: { visible: boolean; controller:ApplicationJob }) {
 const native=isTauri()
 const {job:snapshot,error,pending,run}=controller
 const processing=Boolean(snapshot?.processing)
 const act=(cancel:boolean)=>run(cancel?'cancel':'diagnostic')
 const active = snapshot ? jobActive(snapshot.state) : false
 return <section className="diagnostic-control" hidden={!visible} aria-label="Diagnostic job" data-state={snapshot?.state}>
  <div className="diagnostic-caption"><span>Diagnostic</span><span className="technical">No video processing</span></div>
  <div className="diagnostic-status" role="status" aria-live="polite">
   {!native ? 'Browser preview' : !snapshot ? 'Connecting' : processing ? 'Video processing job' : snapshot.stage === snapshot.state ? snapshot.state : `${snapshot.state} · ${snapshot.stage}`}
   {snapshot && !processing && snapshot.state !== 'Idle' && <span className="technical"> {snapshot.progress.completed}/{snapshot.progress.total} checks</span>}
  </div>
  {!processing&&<progress aria-label="Diagnostic checks completed" max={12} value={snapshot?.progress.completed ?? 0}/>}
  <div className="diagnostic-actions">
   <button className="text-button" disabled={!native || !snapshot || active || pending} onClick={() => void act(false)}>Run diagnostic</button>
   <button className="text-button" disabled={processing || !active || snapshot?.state === 'Cancelling' || pending} onClick={() => void act(true)}>Cancel diagnostic</button>
  </div>
  {(error || snapshot?.error) && <p className="file-error" role="alert">{error || snapshot?.error?.message}</p>}
 </section>
}
