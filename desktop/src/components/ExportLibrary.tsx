import {useEffect,useRef,useState} from 'react'
import type {JobSnapshot} from '../runtime'
import {exportLibrary,exportFileAction} from '../exportLibrary'
import type {ExportFilter} from '../exportLibrary'
import {Icon} from './Icons'
export function Exports({job,onReview}:{job:JobSnapshot|null;onReview:(index:number)=>void}) {
 const [filter,setFilter]=useState<ExportFilter>('all')
 const [busy,setBusy]=useState(false)
 const [message,setMessage]=useState('')
 const live=useRef(true)
 useEffect(()=>{live.current=true;return()=>{live.current=false}},[])
 const {rows,counts,workspace}=exportLibrary(job,filter)
 async function act(index:number,action:'open'|'reveal') {
  if(busy||!job?.jobId)return
  setBusy(true);setMessage('')
  try {await exportFileAction(job.jobId,index,action);if(live.current)setMessage(action==='open'?'Open request sent to Windows.':'Reveal request sent to Windows.')}
  catch(e){if(live.current)setMessage(e&&typeof e==='object'&&'message' in e?String(e.message):'Cannot access this export.')}
  finally{if(live.current)setBusy(false)}
 }
 return <div className="exports-layout">
  <section className="delivery-panel"><h2>Formats</h2><div className="format-art" aria-hidden="true"><div className="landscape-frame"><span/></div><div className="portrait-frame"><span/></div></div>
   <div className="export-filters" aria-label="Export filters">{(['all','shorts','longform'] as const).map(f=><button key={f} aria-pressed={filter===f} onClick={()=>setFilter(f)}>{f==='all'?'All':f==='shorts'?'Shorts':'Long-form'} <span>{counts[f]}</span></button>)}</div>
  </section>
  <section className="export-history" aria-label="Export library"><div className="panel-heading"><span>Export library</span><span>{rows.length} of {counts.all}</span></div>
   {rows.length?<ul className="export-list">{rows.map(r=><li key={r.artifact.path}><div><h2>{r.filename}</h2><p>{r.artifact.kind==='shorts'?'Shorts':'Long-form'} · {r.duration} · {r.size} · {r.format}</p></div><div className="export-actions"><button onClick={()=>onReview(r.index)} aria-label={`Review ${r.filename}`}>Review</button><button disabled={busy} onClick={()=>void act(r.index,'open')} aria-label={`Open ${r.filename}`}>Open</button><button disabled={busy} onClick={()=>void act(r.index,'reveal')} aria-label={`Reveal ${r.filename} in Explorer`}>Reveal</button></div></li>)}</ul>:<div className="export-empty"><Icon name="exports" width="34" height="34"/><h2>{counts.all?'No videos in this filter':'No exports yet'}</h2>{!counts.all&&<p>Complete a processing job to see generated videos.</p>}</div>}
   <p className="export-message" role="status">{busy?'Checking export…':message}</p>
   <div className="destination"><Icon name="folder"/><div><span>Job workspace</span><p>{workspace??'No completed processing job'}</p></div></div>
  </section>
 </div>
}
