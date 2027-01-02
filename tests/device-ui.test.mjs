import test from 'node:test';
import assert from 'node:assert/strict';
import {createApi,classify,parseList} from '../adapters/fnos/server/device-ui/api.mjs';
import {createDeviceModel} from '../adapters/fnos/server/device-ui/model.mjs';
const ref='a'.repeat(64), other='b'.repeat(64), revision='c'.repeat(64);
const caps={list:true,approve:true,deny:true,revoke:true};
const record=(ref,deviceType)=>({ref,deviceType,requestedAt:1000,approvedAt:null,lastSeenAt:null});
const snapshot=(overrides={})=>({ok:true,source:'persisted',runtime:'unconfirmed',mode:'live',observedAt:1000,revision,
 pending:[record(ref,'ios')],authorized:[record(other,'linux')],capabilities:{...caps},...overrides});
const reply=(body,status=200)=>({status,headers:{get:()=> 'application/json'},json:async()=>body});
test('read both lists and capabilities, preserve only supported data',async()=>{
 const calls=[];const api=createApi(async(url,options)=>{calls.push([url,options]);return reply(snapshot());});
 const result=await api.list();assert.equal(result.pending.length,1);assert.equal(result.authorized.length,1);
 assert.equal(result.capabilities.approve,true);assert.equal(calls.length,2);assert.ok(calls.every(c=>c[1].cache==='no-store'));
 assert.throws(()=>parseList(snapshot({authorized:[record(ref,'ios')]})));
});
test('gate closed, legacy mode and disagreement are read-only',async()=>{
 for(const [a,b] of [[snapshot({mode:'legacy'}),snapshot()],[snapshot(),snapshot({capabilities:{...caps,approve:false,deny:false,revoke:false}})],[snapshot(),snapshot({mode:undefined})]]){
 const api=createApi(async(url)=>reply(url.endsWith('/capabilities')?b:a));
 const result=await api.list();assert.deepEqual(result.capabilities,{list:true,approve:false,deny:false,revoke:false});
 }
});
test('all writes use exact contract; malformed response becomes unknown',async()=>{
 for(const action of ['approve','deny','revoke']){
 const api=createApi(async(url,opts)=>{assert.ok(url.endsWith('/'+action));assert.equal(opts.headers['X-AAM-Device-Action'],'1');
 assert.deepEqual(JSON.parse(opts.body),{ref,revision});return reply({ok:true,outcome:'success',persistence:'confirmed',runtime:'confirmed',push:action==='approve'?'not_applicable':'confirmed'});});
 assert.equal((await api.mutate(action,ref,revision)).outcome,'success');
 }
 assert.equal(classify({ok:true,outcome:'success'},200,'approve').outcome,'unknown');
});
test('partial dimensions, timeout and unknown remain distinct',async()=>{
 const partial={ok:false,outcome:'partial',persistence:'confirmed',runtime:'confirmed',push:'pending'};
 assert.deepEqual(classify(partial,503,'revoke'),{outcome:'partial',persistence:'confirmed',runtime:'confirmed',push:'pending'});
 assert.equal(classify(null,504,'approve').outcome,'unknown');assert.equal(classify(null,409,'approve').conflict,true);
 const api=createApi(async(_,opts)=>new Promise((_,reject)=>opts.signal.addEventListener('abort',()=>reject(Error('timeout')))),10);
 assert.equal((await api.mutate('approve',ref,revision)).outcome,'unknown');
});
function harness({states=[snapshot()],result={outcome:'success'},confirm=true}={}){
 let read=0,last,mutations=[],confirms=[];
 const api={list:async()=>{const val=states[Math.min(read++,states.length-1)];if(val instanceof Error)throw val;return val;},
 mutate:async(...args)=>{mutations.push(args);return result;}};
 const model=createDeviceModel(api,state=>last=state,async(...args)=>{confirms.push(args);return typeof confirm==='function'?confirm():confirm;});
 return {model,mutations,confirms,last:()=>last};
}
test('approve/deny/revoke: refresh before and after, confirmation only for destructive operations',async()=>{
 for(const action of ['approve','deny','revoke']){
 const h=harness();await h.model.refresh();await h.model.operate(action,action==='revoke'?other:ref);
 assert.equal(h.mutations.length,1);assert.equal(h.confirms.length,action==='approve'?0:1);assert.equal(h.last().message.outcome,'success');
 }
 const h=harness({confirm:false});await h.model.refresh();await h.model.operate('deny',ref);assert.equal(h.mutations.length,0);
});
test('changed revision or capability cancels write; explicit new click required',async()=>{
 for(const next of [snapshot({revision:'d'.repeat(64)}),snapshot({capabilities:{...caps,approve:false}})]){
 const h=harness({states:[snapshot(),next]});await h.model.refresh();await h.model.operate('approve',ref);
 assert.equal(h.mutations.length,0);assert.equal(h.last().message.outcome,'conflict');
 }
});
test('busy blocks duplicate clicks, refresh and other writes during confirm',async()=>{
 let finish;const h=harness({confirm:()=>new Promise(r=>finish=r)});await h.model.refresh();
 const pending=h.model.operate('deny',ref);await h.model.operate('approve',ref);await h.model.refresh();
 assert.equal(h.mutations.length,0);finish(true);await pending;assert.equal(h.mutations.length,1);
});
test('partial and unknown never retry; failure clears stale data and recovery reads only',async()=>{
 for(const outcome of ['partial','unknown']){
 const h=harness({states:[snapshot(),snapshot(),Error('offline'),snapshot()],result:{outcome}});
 await h.model.refresh();await h.model.operate('approve',ref);assert.equal(h.mutations.length,1);
 assert.equal(h.last().state,null);assert.equal(h.last().message.outcome,outcome);
 await h.model.refresh();assert.equal(h.last().unavailable,false);assert.equal(h.mutations.length,1);
 }
});
test('failed query never shows fabricated counts, disabled action never calls API',async()=>{
 const h=harness({states:[Error('offline'),snapshot({capabilities:{...caps,approve:false}})]});
 await h.model.refresh();assert.equal(h.last().state,null);await h.model.refresh();await h.model.operate('approve',ref);
 assert.equal(h.mutations.length,0);
});

test('sorting by requestedAt and lastSeenAt with approvedAt fallback, invalid last and stable ref tie',async()=>{
 const a='a'.repeat(64), b='b'.repeat(64), c='c'.repeat(64), d='d'.repeat(64), e='e'.repeat(64);
 const pending=[{...record(d,'ios'),requestedAt:null},{...record(c,'ios'),requestedAt:500},
  {...record(b,'ios'),requestedAt:800},{...record(a,'ios'),requestedAt:800}];
 const authorized=[{...record(d,'ios'),approvedAt:null,lastSeenAt:null},
  {...record(c,'ios'),approvedAt:900,lastSeenAt:500},{...record(b,'ios'),approvedAt:800,lastSeenAt:null},
  {...record(a,'ios'),approvedAt:300,lastSeenAt:800},{...record(e,'ios'),approvedAt:null,lastSeenAt:9000000000000000}];
 const original=snapshot({pending,authorized});
 const h=harness({states:[original,original,original]});await h.model.refresh();
 const check=()=>{assert.deepEqual(h.last().state.pending.map(r=>r.ref),[a,b,c,d]);
  assert.deepEqual(h.last().state.authorized.map(r=>r.ref),[a,b,c,d,e]);};
 check();await h.model.refresh();check();await h.model.operate('approve',a);check();
 assert.deepEqual(pending.map(r=>r.ref),[d,c,b,a]);assert.deepEqual(authorized.map(r=>r.ref),[d,c,b,a,e]);
});

test('production recovery status is descriptive and can only narrow real capabilities',async()=>{
 const {authorizationText}=await import('../adapters/fnos/server/device-ui/view.mjs');
 for(const authorization of ['disabled','checking','error','needs_reauthorization']){
  const api=createApi(async url=>reply(url.endsWith('/capabilities')?snapshot({authorization}):snapshot()));
  const result=await api.list();assert.equal(result.authorization,authorization);
  assert.equal(result.capabilities.approve,false);assert.ok(authorizationText(authorization));
 }
 const api=createApi(async url=>reply(url.endsWith('/capabilities')?snapshot({authorization:'enabled'}):snapshot({capabilities:{...caps,approve:false}})));
 const result=await api.list();assert.equal(result.authorization,'error');assert.equal(result.capabilities.deny,false);
 const good=createApi(async url=>reply(url.endsWith('/capabilities')?snapshot({authorization:'enabled'}):snapshot()));
 assert.equal((await good.list()).capabilities.approve,true);
});
test('failed listing retains only sanitized authorization state and no stale write capability',async()=>{
 const api=createApi(async url=>url.endsWith('/capabilities')?reply({ok:false,authorization:'checking'},503):reply({ok:false},503));
 let last;const model=createDeviceModel(api,state=>last=state,async()=>true);
 await model.refresh();assert.equal(last.state,null);assert.equal(last.authorization,'checking');assert.equal(last.unavailable,true);
 const malformed=createApi(async()=>reply({ok:false,authorization:'secret fixture'},503));
 await assert.rejects(malformed.list(),err=>err.authorization===null);
});

test('note fields and browser type are sanitized; no internal identifier in UI',async()=>{
 const row={...record(other,'linux'),browserType:'firefox',note:'<b>test</b>',noteEditable:true,noteKey:'d'.repeat(64)};
 const current=snapshot({authorized:[row],notesAvailable:true});
 const result=parseList(current);
 assert.equal(result.authorized[0].browserType,'firefox');
 assert.equal(result.authorized[0].note,'<b>test</b>');
 assert.ok(!('noteKey' in result.authorized[0]));
 assert.throws(()=>parseList(snapshot({authorized:[{...row,browserType:'raw UA'}]})));
 const api=createApi(async url=>reply(url.endsWith('/capabilities')?snapshot({capabilities:{...caps,revoke:false}}):current));
 assert.equal((await api.list()).authorized[0].noteEditable,false);
});
test('note editing uses ref/revision, no retry on unknown and blocks repeated clicks',async()=>{
 const row={...record(other,'linux'),note:'',noteEditable:true};
 const state=snapshot({authorized:[row]});
 let last,done,calls=[];
 const api={list:async()=>state,note:async(...args)=>{calls.push(args);return {outcome:'note_unknown'};}};
 const model=createDeviceModel(api,s=>last=s,()=>true,()=>new Promise(r=>done=r));
 await model.refresh();
 const edit=model.edit(other);
 await model.edit(other);
 done('办公电脑');await edit;
 assert.deepEqual(calls,[[other,revision,'办公电脑']]);
 assert.equal(last.message.outcome,'note_unknown');
});
test('note write fails closed on stale revision and returns explicit outcomes',async()=>{
 const row={...record(other,'linux'),note:'',noteEditable:true};
 let reads=0,calls=0,last;
 const api={list:async()=>snapshot({authorized:[row],revision:reads++?ref:revision}),note:async()=>{calls++;}};
 const model=createDeviceModel(api,s=>last=s,()=>true,()=> 'new');
 await model.refresh();await model.edit(other);
 assert.equal(calls,0);assert.equal(last.message.outcome,'conflict');
 const client=createApi(async(url,opts)=>{
   assert.ok(url.endsWith('/note'));assert.deepEqual(JSON.parse(opts.body),{ref:other,revision,note:''});
   return reply({ok:true,outcome:'success'});
 });
 assert.equal((await client.note(other,revision,'')).outcome,'note_saved');
});
