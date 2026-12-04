import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {requestReviewMedia,parseReviewMediaReference} from '../src/reviewMedia.ts'
const valid={jobId:'job-1',artifactIndex:5,url:'http://review-media.localhost/job-1-1',mimeType:'video/mp4'}
test('media bridge forwards only job identity and original artifact index',async()=>{
 let args
 assert.deepEqual(await requestReviewMedia('job-1',5,true,async(...a)=>{args=a;return valid}),valid)
 assert.deepEqual(args,['authorize_review_media',{jobId:'job-1',artifactIndex:5}])
 assert.notEqual(parseReviewMediaReference(valid,'job-1',5),valid)
})
test('media bridge rejects malformed references, paths and identity mismatches',()=>{
 for (const value of [null,{}, {...valid,jobId:'other'},{...valid,artifactIndex:0},{...valid,mimeType:'text/html'},{...valid,path:'C:/x.mp4'},
  ...['http://review-media.localhost/other-job-1','file:///C:/x.mp4','https://evil/1','http://review-media.localhost.evil/1','http://review-media.localhost/../1','http://review-media.localhost/1?q=x','http://review-media.localhost/0','http://review-media.localhost/1#x'].map(url=>({...valid,url}))]) {
  assert.throws(()=>parseReviewMediaReference(value,'job-1',5))
 }
})
test('browser preview never calls native authorization',async()=>{
 assert.equal(await requestReviewMedia('job-1',0,false,()=>{throw Error('must not invoke')}),null)
})
test('media bridge preserves native rejection and rejects invalid indexes before invocation',async()=>{
 await assert.rejects(requestReviewMedia('job-1',0,true,async()=>{throw Error('revoked')}),/revoked/)
 for (const i of [-1,NaN,Infinity,0.5]) await assert.rejects(requestReviewMedia('job-1',i,true,()=>{throw Error('must not invoke')}),/Invalid artifact/)
})
test('transport does not enable production playback or broad filesystem scopes',()=>{
 const read=p=>readFileSync(new URL(p,import.meta.url),'utf8')
 assert.match(read('../src/components/Workspaces.tsx'),/<button disabled aria-label="Play selected video">/)
 assert.doesNotMatch(read('../src/components/Workspaces.tsx'),/<video/)
 const config=JSON.parse(read('../src-tauri/tauri.conf.json'))
 assert.equal(config.app.security.assetProtocol,undefined)
 assert.match(config.app.security.csp,/media-src http:\/\/review-media.localhost;/)
 assert.match(read('../src-tauri/capabilities/runtime.json'),/allow-authorize-review-media/)
})
