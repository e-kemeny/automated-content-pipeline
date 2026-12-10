import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {exportLibrary,selectExportForReview,exportFileAction} from '../src/exportLibrary.ts'
const artifacts=['analysis','shorts','longform','review'].map((kind,i)=>({kind,path:`C:/job/空 clip ${i}.${i===1||i===2?'mp4':'json'}`,size_bytes:1048576,sha256:'a'.repeat(64),duration_seconds:i===1||i===2?12.5:null}))
const job={jobId:'job-1',revision:4,state:'Completed',processing:{workspace:'C:/job',artifacts}}
test('export library filters real videos, preserves native indices and formats actual metadata',()=>{
 const all=exportLibrary(job);assert.deepEqual(all.counts,{all:2,shorts:1,longform:1});assert.deepEqual(all.rows.map(r=>r.index),[1,2])
 assert.equal(all.rows[0].filename,'空 clip 1.mp4');assert.equal(all.rows[0].duration,'12.50 s');assert.equal(all.rows[0].size,'1.00 MiB');assert.equal(all.rows[0].format,'MP4')
 assert.equal(exportLibrary(job,'shorts').rows.length,1);assert.equal(exportLibrary(job,'longform').rows[0].index,2)
})
test('empty unfinished failed cancelled and diagnostic jobs never expose completed exports',()=>{
 for(const value of [null,{...job,processing:null},...['Idle','Starting','Running','Cancelling','Cancelled','Failed'].map(state=>({...job,state}))]){
  const x=exportLibrary(value);assert.equal(x.rows.length,0);assert.equal(x.counts.all,0);assert.equal(x.workspace,null)
 }
})
test('Review action selects existing artifact before navigation and rejects obsolete indices',()=>{
 const calls=[];assert.equal(selectExportForReview(job,2,p=>calls.push(p),()=>calls.push('review')),true)
 assert.deepEqual(calls,[artifacts[2].path,'review'])
 for(const j of [null,{...job,state:'Running'}])assert.equal(selectExportForReview(j,2,()=>assert.fail(),()=>assert.fail()),false)
 assert.equal(selectExportForReview(job,0,()=>assert.fail(),()=>assert.fail()),false)
})
test('replacement derives new library without retaining old paths',()=>{
 const replacement={...job,jobId:'new',processing:{workspace:'C:/new',artifacts:artifacts.map(a=>({...a,path:a.path.replace('/job/','/new/')}))}}
 assert.ok(exportLibrary(replacement).rows.every(r=>r.artifact.path.startsWith('C:/new/')))
 assert.equal(exportLibrary({...replacement,state:'Starting'}).counts.all,0)
})
test('file action bridge forwards identity and enum only, never paths',async()=>{
 for(const action of ['open','reveal'])await exportFileAction('job-1',2,action,true,async(cmd,args)=>{
  assert.equal(cmd,'export_file_action');assert.deepEqual(args,{jobId:'job-1',artifactIndex:2,action});return null
 })
})
test('browser invalid requests native denials and malformed replies fail clearly',async()=>{
 await assert.rejects(exportFileAction('job-1',1,'open',false,()=>assert.fail()),/desktop/)
 for(const index of [-1,1.5,NaN])await assert.rejects(exportFileAction('job-1',index,'open',true,()=>assert.fail()),/Invalid/)
 await assert.rejects(exportFileAction('job-1',1,'delete',true,()=>assert.fail()),/Invalid/)
 await assert.rejects(exportFileAction('job-1',1,'open',true,async()=>{throw Error('missing or unauthorized')}),/missing/)
 await assert.rejects(exportFileAction('job-1',1,'open',true,async()=>true),/Invalid/)
})
test('UI is replacement-keyed, uses shared selection and narrow permission; playback shortcuts remain',()=>{
 const read=p=>readFileSync(new URL(p,import.meta.url),'utf8')
 assert.match(read('../src/App.tsx'),/selectExportForReview\(controller.job,index,controller.select/)
 assert.match(read('../src/App.tsx'),/<Exports key=/)
 assert.match(read('../src/components/ExportLibrary.tsx'),/aria-pressed=\{filter===f\}/)
 assert.match(read('../src/components/ExportLibrary.tsx'),/if\(live.current\)/)
 const caps=JSON.parse(read('../src-tauri/capabilities/runtime.json')).permissions
 assert.ok(caps.includes('allow-export-file-action'));assert.ok(caps.every(p=>!p.startsWith('shell:')&&!p.startsWith('fs:')))
 assert.match(read('../src/components/ReviewPlayback.tsx'),/onKeyDown/)
})
