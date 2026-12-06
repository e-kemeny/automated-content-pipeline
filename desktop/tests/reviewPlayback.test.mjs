import test from 'node:test'
import assert from 'node:assert/strict'
import {attachPlayback,authorizationQueue,playbackTarget,boundedTime,clockTime,validDuration} from '../src/reviewPlayback.ts'
const target={jobId:'job-1',artifactIndex:2,key:'one'}
const ref={jobId:'job-1',artifactIndex:2,url:'http://review-media.localhost/job-1-1',mimeType:'video/mp4'}
const tick=()=>new Promise(r=>setImmediate(r))
class Video extends EventTarget {
 src='';duration=NaN;currentTime=0;paused=true;ended=false;seeking=false;volume=1;muted=false;loads=0;pauses=0;plays=0
 load(){this.loads++}
 pause(){this.pauses++;this.paused=true;this.dispatchEvent(new Event('pause'))}
 async play(){this.plays++;this.paused=false;this.ended=false;this.dispatchEvent(new Event('play'))}
 removeAttribute(name){if(name==='src')this.src=''}
 event(name){this.dispatchEvent(new Event(name))}
}
function setup(request=async()=>ref){const video=new Video();let state;const player=attachPlayback(video,target,s=>state=s,request);return {video,player,get state(){return state}}}
function metadata(x){x.video.duration=15;x.video.event('loadedmetadata')}
test('selected completed artifact maps to original native index, not filtered index',()=>{
 const a={path:'C:/video.mp4',kind:'shorts',duration_seconds:15,sha256:'a'}
 const job={jobId:'job-1',revision:2,state:'Completed',processing:{artifacts:[{kind:'analysis'},a]}}
 assert.equal(playbackTarget(job,a).artifactIndex,1)
 assert.equal(playbackTarget(job,{...a,sha256:'b'}),null)
 for(const state of ['Running','Failed','Cancelled','Starting'])assert.equal(playbackTarget({...job,state},a),null)
 assert.equal(playbackTarget({...job,processing:null},a),null)
 assert.equal(playbackTarget(job,null),null)
 assert.notEqual(playbackTarget(job,a).key,playbackTarget({...job,revision:3},a).key)
})
test('authorization loads only the returned reference and does not autoplay',async()=>{
 let passed;const x=setup(async(t)=>{passed=t;return ref});await tick()
 assert.equal(passed,target);assert.equal(x.video.src,ref.url);assert.equal(x.state.phase,'loading');assert.equal(x.video.plays,0)
 metadata(x);assert.equal(x.state.phase,'ready');x.player.dispose()
})
test('disposed player ignores late successful and failed authorization',async()=>{
 for(const failure of [false,true]){let finish;const x=setup(()=>new Promise((resolve,reject)=>{finish=failure?reject:resolve}));x.player.dispose();const before=x.state;finish(failure?Error('stale'):ref);await tick();assert.equal(x.video.src,'');assert.equal(x.state,before)}
})
test('queue serializes rapid switches across mounts and skips obsolete requests',async()=>{
 const calls=[];let finish
 const q=authorizationQueue(async(job,index)=>{calls.push(index);if(index===2)return new Promise(r=>finish=r);return {...ref,artifactIndex:index}})
 let firstLive=true;const first=q(target,()=>firstLive);await tick();firstLive=false
 const skipped=q({...target,artifactIndex:3},()=>false)
 const newest=q({...target,artifactIndex:4},()=>true)
 assert.deepEqual(calls,[2]);finish(ref);await first;assert.equal(await skipped,null);await newest;assert.deepEqual(calls,[2,4])
})
test('queue recovers after authorization failure',async()=>{
 let calls=0;const q=authorizationQueue(async()=>{if(++calls===1)throw Error('missing');return ref})
 await assert.rejects(q(target,()=>true),/missing/);assert.deepEqual(await q(target,()=>true),ref)
})
test('play pause time seeking volume and ended follow real media events',async()=>{
 const x=setup();await tick();metadata(x)
 await x.player.toggle();assert.equal(x.state.playing,true)
 await x.player.toggle();assert.equal(x.state.playing,false)
 x.video.currentTime=6;x.video.event('timeupdate');assert.equal(x.state.time,6)
 x.video.seeking=true;x.video.event('seeking');assert.equal(x.state.seeking,true)
 x.video.seeking=false;x.video.event('seeked');assert.equal(x.state.seeking,false)
 x.player.volume(.4);x.video.event('volumechange');assert.equal(x.state.volume,.4)
 x.player.mute();x.video.event('volumechange');assert.equal(x.state.muted,true)
 x.player.volume(.8);x.video.event('volumechange');assert.equal(x.state.muted,false)
 x.video.ended=true;x.video.paused=true;x.video.event('ended');assert.equal(x.state.ended,true)
 await x.player.toggle();assert.equal(x.video.currentTime,0);assert.equal(x.state.ended,false);x.player.dispose()
})
test('play promise does not imply playing before an event and stale rejection is ignored',async()=>{
 const x=setup();await tick();metadata(x);let reject
 x.video.play=()=>new Promise((_,r)=>reject=r)
 const pending=x.player.toggle();assert.equal(x.state.playing,false)
 x.player.dispose();const before=x.state;reject(Error('late abort'));await pending;assert.equal(x.state,before)
})
test('timeline bounds and invalid duration never fabricate timing',async()=>{
 for(const n of [NaN,Infinity,-1,0])assert.equal(validDuration(n),0)
 assert.equal(boundedTime(25,15),15);assert.equal(boundedTime(-2,15),0);assert.equal(boundedTime(NaN,15),0)
 assert.equal(clockTime(NaN),'--:--');assert.equal(clockTime(65.9),'1:05')
 const x=setup();await tick();x.player.seek(3);assert.equal(x.video.currentTime,0)
 metadata(x);x.player.seek(99);assert.equal(x.video.currentTime,15);x.player.seek(3);assert.equal(x.video.currentTime,3)
 x.video.duration=Infinity;x.video.event('durationchange');assert.equal(x.state.duration,0);x.player.seek(8);assert.equal(x.video.currentTime,3);x.player.dispose()
})
test('authorization failures, unsupported media and play rejection are explicit errors',async()=>{
 const a=setup(async()=>{throw {message:'file changed'}});await tick();assert.match(a.state.message,/file changed/);assert.equal(a.state.phase,'error');a.player.dispose()
 const x=setup();await tick();metadata(x);x.video.event('error');assert.equal(x.state.phase,'error');assert.match(x.state.message,/unavailable or unsupported/);x.player.dispose()
 const y=setup();await tick();metadata(y);y.video.play=async()=>{throw Error('blocked')};await y.player.toggle();assert.equal(y.state.phase,'error');assert.equal(y.state.playing,false);y.player.dispose()
})
test('navigation cleanup pauses clears src reloads and detaches events; return does not resume',async()=>{
 const x=setup();await tick();metadata(x);await x.player.toggle();x.player.dispose();const before=x.state
 assert.equal(x.video.paused,true);assert.equal(x.video.src,'');assert.equal(x.video.loads,2)
 x.video.event('timeupdate');assert.equal(x.state,before)
 const next=setup();await tick();metadata(next);assert.equal(next.video.plays,0);assert.equal(next.state.playing,false);next.player.dispose()
})
test('browser fallback stays empty and controls cannot initiate playback',async()=>{
 const x=setup(async()=>null);await tick();assert.equal(x.state.phase,'browser');assert.equal(x.video.src,'');await x.player.toggle();assert.equal(x.video.plays,0);x.player.dispose()
})

function keyEvent(key,overrides={}) {
 const viewer={};return {key,target:viewer,currentTarget:viewer,defaultPrevented:false,altKey:false,ctrlKey:false,metaKey:false,shiftKey:false,isComposing:false,repeat:false,preventDefault(){this.defaultPrevented=true},...overrides}
}
test('focused viewer shortcuts toggle playback and mute; repeated toggles do not oscillate',async()=>{
 const x=setup();await tick();metadata(x)
 const space=keyEvent(' ');x.player.keydown(space);assert.equal(space.defaultPrevented,true);assert.equal(x.video.paused,false)
 x.player.keydown(keyEvent(' ',{repeat:true}));assert.equal(x.video.plays,1)
 x.player.keydown(keyEvent(' '));assert.equal(x.video.paused,true)
 x.player.keydown(keyEvent('m'));assert.equal(x.video.muted,true)
 x.player.keydown(keyEvent('m',{repeat:true}));assert.equal(x.video.muted,true)
 x.player.keydown(keyEvent('M'));assert.equal(x.video.muted,false);x.player.dispose()
})
test('arrow shortcuts seek five seconds and adjust volume ten percent with clamping',async()=>{
 const x=setup();await tick();metadata(x);x.video.currentTime=7;x.video.volume=.5
 x.player.keydown(keyEvent('ArrowLeft'));assert.equal(x.video.currentTime,2)
 x.player.keydown(keyEvent('ArrowRight'));assert.equal(x.video.currentTime,7)
 x.player.keydown(keyEvent('ArrowUp'));assert.equal(x.video.volume,.6)
 x.player.keydown(keyEvent('ArrowDown'));assert.equal(x.video.volume,.5)
 x.video.currentTime=14;x.player.keydown(keyEvent('ArrowRight'));assert.equal(x.video.currentTime,15)
 x.video.currentTime=1;x.player.keydown(keyEvent('ArrowLeft'));assert.equal(x.video.currentTime,0)
 x.video.volume=.95;x.player.keydown(keyEvent('ArrowUp'));assert.equal(x.video.volume,1)
 x.video.volume=.05;x.player.keydown(keyEvent('ArrowDown'));assert.equal(x.video.volume,0);x.player.dispose()
})
test('shortcuts preserve descendant controls, navigation, modifiers and unavailable media',async()=>{
 const x=setup();const loading=keyEvent(' ');x.player.keydown(loading);assert.equal(loading.defaultPrevented,false)
 await tick();metadata(x)
 for(const overrides of [{key:'Tab'},{key:'Enter'},{key:'x'},{target:{}},{ctrlKey:true},{altKey:true},{metaKey:true},{shiftKey:true},{isComposing:true}]){
  const event=keyEvent('ArrowRight',overrides);x.player.keydown(event);assert.equal(event.defaultPrevented,false);assert.equal(x.video.currentTime,0)
 }
 const handled=keyEvent('ArrowRight',{defaultPrevented:true});x.player.keydown(handled);assert.equal(x.video.currentTime,0)
 x.video.duration=NaN;const invalid=keyEvent('ArrowRight');x.player.keydown(invalid);assert.equal(invalid.defaultPrevented,false)
 x.player.dispose();const disposed=keyEvent(' ');x.player.keydown(disposed);assert.equal(disposed.defaultPrevented,false)
})
