import {invoke,isTauri} from '@tauri-apps/api/core'
import type {JobSnapshot} from './runtime.ts'
import {getPlayableArtifacts} from './review.ts'
import {formatBytes,formatDuration} from './mediaFormatting.ts'
export type ExportFilter='all'|'shorts'|'longform'
export function exportLibrary(job:JobSnapshot|null,filter:ExportFilter='all') {
 const videos=getPlayableArtifacts(job)
 const counts={all:videos.length,shorts:videos.filter(a=>a.kind==='shorts').length,longform:videos.filter(a=>a.kind==='longform').length}
 const rows=videos.filter(a=>filter==='all'||a.kind===filter).map(a=>({
  artifact:a,index:job!.processing!.artifacts.indexOf(a),filename:a.path.split(/[\\/]/).pop()||a.path,
  duration:formatDuration(a.duration_seconds),size:formatBytes(a.size_bytes),
  format:a.path.split('.').pop()?.toUpperCase()||'Unavailable',
 }))
 return {rows,counts,workspace:videos.length?job!.processing!.workspace:null}
}
export function selectExportForReview(job:JobSnapshot|null,index:number,select:(path:string)=>void,navigate:()=>void) {
 const row=exportLibrary(job).rows.find(r=>r.index===index)
 if(!row)return false
 select(row.artifact.path);navigate();return true
}
export async function exportFileAction(jobId:string,index:number,action:'open'|'reveal',native=isTauri(),transport:typeof invoke=invoke):Promise<void> {
 if(!native)throw Error('File actions require the desktop application.')
 if(!jobId||!Number.isSafeInteger(index)||index<0||!['open','reveal'].includes(action))throw Error('Invalid export reference')
 const result=await transport('export_file_action',{jobId,artifactIndex:index,action})
 if(result!==null)throw Error('Invalid file-action response')
}
