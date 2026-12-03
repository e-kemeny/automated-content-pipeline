import test from 'node:test'
import assert from 'node:assert/strict'
import { createApplicationJob } from '../src/applicationJob.ts'
import { getPlayableArtifacts } from '../src/review.ts'
import { readFileSync } from 'node:fs'
const idle={jobId:null,revision:0,state:'Idle',stage:'Idle',startedAt:null,finishedAt:null,progress:{completed:0,total:12},error:null}
const artifacts=['shorts','shorts','shorts','shorts','shorts','longform','review','analysis'].map((kind,i)=>({path:`C:/job/clip-${i}.mp4`,kind,size_bytes:10,sha256:'a'.repeat(64),duration_seconds:i<6?15:null}))
const complete={...idle,jobId:'job-1',revision:4,state:'Completed',stage:'Completed',startedAt:1,finishedAt:2,progress:{completed:0,total:0},processing:{workspace:'C:/job',mode:'both',artifacts}}
function setup(initial=idle) {
 let update, failure, watches=0, stops=0, current=initial, calls=[]
 const focus=new EventTarget()
 const deps={watch:async(u,f)=>{watches++;update=u;failure=f;u(current);return()=>{stops++}},get:async()=>current,
 start:async mode=>{calls.push(mode);return current},diagnostic:async()=>current,cancel:async id=>{calls.push(id);return current}}
 const controller=createApplicationJob(deps)
 const disconnect=controller.connect(focus)
 return {controller,disconnect,focus,deps,emit:s=>update(s),fail:e=>failure(e),set:s=>current=s,calls,counts:()=>({watches,stops})}
}
test('one shared snapshot serves workspaces and rejects stale revisions',()=>{
 const x=setup();let studio,review
 x.controller.subscribe(()=>studio=x.controller.getSnapshot())
 x.controller.subscribe(()=>review=x.controller.getSnapshot())
 x.emit(complete);x.emit(idle)
 assert.equal(studio,review);assert.equal(studio.job.revision,4)
 assert.equal(getPlayableArtifacts(review.job).length,6)
 assert.equal(x.counts().watches,1);x.disconnect()
})
test('selection persists on same result and ignores invalid artifact paths',()=>{
 const x=setup(complete);x.controller.select(artifacts[5].path)
 x.emit({...complete,revision:5});assert.equal(x.controller.getSnapshot().selectedPath,artifacts[5].path)
 x.controller.select(artifacts[6].path);assert.equal(x.controller.getSnapshot().selectedPath,artifacts[5].path)
 x.controller.select('C:/arbitrary.mp4');assert.equal(x.controller.getSnapshot().selectedPath,artifacts[5].path)
 x.disconnect()
})
test('replacement job or changed artifact identity clears selection',()=>{
 for(const replacement of [{...complete,jobId:'job-2',revision:5},{...complete,revision:5,processing:{...complete.processing,artifacts:artifacts.map(a=>({...a,sha256:'b'.repeat(64)}))}}]) {
  const x=setup(complete);x.controller.select(artifacts[0].path);x.emit(replacement)
  assert.equal(x.controller.getSnapshot().selectedPath,null);x.disconnect()
 }
})
test('failed cancelled unfinished and diagnostic snapshots exclude videos and clear selection',()=>{
 for(const phase of ['Starting','Running','Cancelling','Cancelled','Failed','diagnostic']) {
  const x=setup(complete);x.controller.select(artifacts[0].path)
  const next=phase==='diagnostic'?{...idle,jobId:'diag',revision:5,state:'Completed',stage:'Completed',startedAt:1,finishedAt:2,progress:{completed:12,total:12}}:
   {...complete,revision:5,state:phase,finishedAt:['Failed','Cancelled'].includes(phase)?2:null,processing:{...complete.processing,artifacts:[]},error:phase==='Failed'?{code:'failed',message:'failed',stderr:''}:null}
  x.emit(next);assert.deepEqual(getPlayableArtifacts(x.controller.getSnapshot().job),[])
  assert.equal(x.controller.getSnapshot().selectedPath,null);x.disconnect()
 }
})
test('command responses share revision protection; cancel and mode are forwarded',async()=>{
 const x=setup();x.set(complete);await x.controller.run('processing','shorts');assert.equal(x.calls[0],'shorts')
 x.set(idle);await x.controller.run('cancel');assert.equal(x.calls[1],'job-1')
 assert.equal(x.controller.getSnapshot().job.revision,4);assert.equal(x.controller.getSnapshot().pending,false);x.disconnect()
})
test('failed command reconciles native state and keeps error; duplicate pending command ignored',async()=>{
 const x=setup();let reject
 x.deps.start=()=>new Promise((_,r)=>reject=r)
 const run=x.controller.run('processing');assert.equal(x.controller.getSnapshot().pending,true)
 await x.controller.run('diagnostic');x.set(complete);reject(new Error('busy'));await run
 assert.equal(x.controller.getSnapshot().job.state,'Completed');assert.equal(x.controller.getSnapshot().error,'busy')
 x.deps.start=async()=>{throw new Error('original failure')};x.deps.get=async()=>{throw new Error('reconciliation failed')}
 await x.controller.run('processing');assert.equal(x.controller.getSnapshot().error,'original failure');x.disconnect()
})
test('focus reconciliation and disposal retain one connection; browser stays empty',async()=>{
 const x=setup();x.set(complete);x.focus.dispatchEvent(new Event('focus'));await Promise.resolve()
 assert.equal(x.controller.getSnapshot().job.state,'Completed');x.disconnect();await Promise.resolve()
 x.emit({...complete,revision:10});assert.equal(x.controller.getSnapshot().job.revision,4)
 assert.deepEqual(x.counts(),{watches:1,stops:1})
 const c=createApplicationJob({watch:async()=>()=>{},get:async()=>null,start:async()=>null,diagnostic:async()=>null,cancel:async()=>null})
 await c.run('processing');assert.deepEqual(getPlayableArtifacts(c.getSnapshot().job),[])
})
test('Studio and diagnostic panel do not own subscriptions; Review cannot initiate media access',()=>{
 const read=p=>readFileSync(new URL(p,import.meta.url),'utf8')
 for(const p of ['../src/components/ProcessingStudio.tsx','../src/components/DiagnosticJob.tsx'])assert.doesNotMatch(read(p),/watchDiagnosticJob|setJob|setSnapshot/)
 const review=read('../src/components/Workspaces.tsx')
 assert.match(review,/aria-pressed=\{selected\?\.path===a.path\}/)
 assert.match(review,/<button disabled aria-label="Play selected video">/)
 assert.doesNotMatch(review,/<video|convertFileSrc|asset:\/\//)
})
