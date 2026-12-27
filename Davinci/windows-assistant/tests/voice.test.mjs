import test from 'node:test';
import assert from 'node:assert/strict';
import {VoiceInput,appendTranscript} from '../voice.mjs';

function harness(overrides={}){
  const states=[],transcripts=[],completed=[],errors=[],timers=new Map();let next=0;
  const rec={started:0,stopped:0,aborted:0,start(){this.started++;},stop(){this.stopped++;},abort(){this.aborted++;}};
  const voice=new VoiceInput({createRecognition:()=>rec,onState:s=>states.push(s),onTranscript:(f,i)=>transcripts.push([f,i]),onComplete:t=>completed.push(t),onError:e=>errors.push(e),schedule:(fn,ms)=>{timers.set(++next,{fn,ms});return next;},unschedule:id=>timers.delete(id),...overrides});
  const result=(...items)=>({results:items.map(([text,final])=>Object.assign([{transcript:text}],{isFinal:final}))});
  return {voice,rec,states,transcripts,completed,errors,timers,result};
}
test('microphone is never started by construction',()=>{const h=harness();assert.equal(h.rec.started,0);assert.equal(h.voice.active,false);});
test('dictation only commits final text after stopping; cumulative results do not duplicate',()=>{
  const h=harness();h.voice.start('hi-IN');assert.equal(h.rec.lang,'hi-IN');h.rec.onstart();
  h.rec.onresult(h.result(['Hello',true],['wor',false]));
  h.rec.onresult(h.result(['Hello',true],['world',true]));
  assert.deepEqual(h.completed,[]);h.voice.stop();assert.equal(h.rec.stopped,1);h.rec.onend();
  assert.deepEqual(h.completed,['Hello world']);assert.equal(h.voice.active,false);assert.equal(h.timers.size,0);
});
test('cancel discards captured speech and ignores late events',()=>{
  const h=harness();h.voice.start();h.rec.onstart();const late=h.rec.onresult;const end=h.rec.onend;
  h.rec.onresult(h.result(['Do not send',true]));h.voice.cancel();late(h.result(['late text',true]));end();
  assert.deepEqual(h.completed,[]);assert.equal(h.rec.aborted,1);assert.equal(h.voice.active,false);
});
test('permission errors restore idle state and preserve prompt',()=>{
  const h=harness();h.voice.start();h.rec.onerror({error:'not-allowed'});
  assert.equal(h.voice.active,false);assert.match(h.errors[0],/denied/);assert.deepEqual(h.completed,[]);assert.equal(h.timers.size,0);
});
test('unsupported browser reports a useful error without activating',()=>{
  const h=harness({createRecognition:null});assert.equal(h.voice.start(),false);assert.match(h.errors[0],/not supported/);assert.equal(h.voice.active,false);
});
test('one recognizer at a time, no automatic restart',()=>{
  const h=harness();h.voice.start();assert.equal(h.voice.start(),false);h.rec.onstart();h.rec.onend();
  assert.equal(h.rec.started,1);assert.equal(h.voice.active,false);assert.match(h.errors[0],/No final transcript/);
});
test('duration limit stops listening and fallback aborts if onend never arrives',()=>{
  const h=harness();h.voice.start();h.rec.onstart();h.rec.onresult(h.result(['Keep this',true]));
  [...h.timers.values()].find(t=>t.ms===60000).fn();assert.equal(h.rec.stopped,1);
  [...h.timers.values()].find(t=>t.ms===3000).fn();assert.equal(h.voice.active,false);assert.deepEqual(h.completed,['Keep this']);
});
test('startup timeout cancels a hanging microphone request',()=>{
  const h=harness();h.voice.start();[...h.timers.values()].find(t=>t.ms===20000).fn();assert.equal(h.voice.active,false);assert.match(h.errors[0],/did not start/);
});
test('a synchronous start failure releases state',()=>{
  const h=harness();h.rec.start=()=>{throw new Error('blocked');};assert.equal(h.voice.start(),false);assert.equal(h.voice.active,false);assert.equal(h.timers.size,0);
});
test('interim text alone is never submitted as a final transcript',()=>{
  const h=harness();h.voice.start();h.rec.onstart();h.rec.onresult(h.result(['uncertain',false]));h.voice.stop();h.rec.onend();assert.deepEqual(h.completed,[]);assert.equal(h.errors.length,1);
});
test('existing prompt is preserved and oversize additions fail without truncating',()=>{
  assert.equal(appendTranscript('Review this code.','Find bugs.'),'Review this code.\nFind bugs.');
  assert.equal(appendTranscript('','नमस्ते'),'नमस्ते');assert.equal(appendTranscript('keep  ',''),'keep  ');
  assert.throws(()=>appendTranscript('abcd','ef',5),/limit/);
});
