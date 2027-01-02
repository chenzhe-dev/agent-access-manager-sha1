import test from 'node:test';
import assert from 'node:assert/strict';
import {createNetworkApi,parseInventory,parseDiagnostic} from '../adapters/fnos/server/network-ui/api.mjs';
import {createNetworkModel} from '../adapters/fnos/server/network-ui/model.mjs';
const address='2606:4700::1';
const service={service:'Codex Mobile',scheme:'https',port:3443,target:'interface_ipv6_candidates'};
const row={family:6,prefixLength:64,type:'global_unicast',status:'available',temporary:false,deprecated:false,candidate:true};
const snapshot=(reveal=false,at=123)=>({state:'normal',reason:null,interface:'eth0',interfaces:[{name:'eth0',state:'UP',administrativeUp:true}],
 checkedAt:at,lastValidAt:at,lastChange:null,recoveredAt:null,candidateCount:1,revealed:reveal,service,addresses:[{...row,...(reveal?{address}:{})}]});
const stage={status:'normal',reason:null};
const diagnostic={scope:'nas_local',ready:true,repairable:false,checkedAt:123,service,address:stage,stages:{tcp:stage,tls:stage,https:stage,websocket:stage},attempted:1,candidateCount:1,certificateFailures:0,unreadyTargets:0};
const reply=body=>({status:200,headers:{get:()=> 'application/json'},json:async()=>body});
test('default requests do not fetch or retain raw address; explicit reveal header',async()=>{
 const calls=[];const api=createNetworkApi(async(url,options)=>{calls.push([url,options]);return reply(url.endsWith('/addresses')?snapshot(true):snapshot());});
 const state=await api.status();assert.equal(state.addresses[0].address,undefined);
 assert.equal((await api.reveal()).addresses[0].address,address);
 assert.equal(calls[0][1].headers,undefined);
 assert.deepEqual(calls[1][1].headers,{'X-AAM-Network-View':'1'});
 assert.ok(calls.every(([,o])=>o.cache==='no-store'&&o.credentials==='same-origin'&&o.redirect==='error'));
 const injected=snapshot();injected.addresses[0].address=address;assert.equal(parseInventory(injected).addresses[0].address,undefined);
});
test('diagnosis cannot claim external or combine contradictory readiness',()=>{
 assert.equal(parseDiagnostic(diagnostic).scope,'nas_local');
 assert.throws(()=>parseDiagnostic({...diagnostic,scope:'external'}));
 assert.throws(()=>parseDiagnostic({...diagnostic,stages:{...diagnostic.stages,tls:{status:'abnormal',reason:'certificate_verification_failed'}}}));
 assert.throws(()=>parseDiagnostic({...diagnostic,certificateFailures:2}));
 const incomplete={...diagnostic,ready:false,stages:{...diagnostic.stages,tls:{status:'abnormal',reason:'certificate_verification_failed'},https:{status:'unknown',reason:null},websocket:{status:'unknown',reason:null}},certificateFailures:1,unreadyTargets:1};
 assert.equal(parseDiagnostic(incomplete).stages.tls.reason,'certificate_verification_failed');
});
test('explicit reveal, hide and stale observation invalidation',async()=>{
 let last,next=snapshot();
 const model=createNetworkModel({status:async()=>next,reveal:async()=>snapshot(true)},s=>last=s);
 await model.refresh();assert.equal(last.details,null);
 await model.reveal();assert.equal(last.details.addresses[0].address,address);
 assert.equal(last.snapshot.addresses[0].address,undefined);
 await model.refresh();assert.ok(last.details);
 next=snapshot(false,124);await model.refresh();assert.equal(last.details,null);
 await model.reveal();model.hide();assert.equal(last.details,null);
});
test('hide while in flight and repeated reveals do not expose late address',async()=>{
 let done,last,reads=0;
 const model=createNetworkModel({reveal:()=>{reads++;return new Promise(resolve=>done=resolve);}},s=>last=s);
 const request=model.reveal();await model.reveal();assert.equal(reads,1);
 model.hide();done(snapshot(true));await request;assert.equal(last.details,null);
 assert.equal(last.snapshot.addresses[0].address,undefined);
});
test('failed query clears displayed details and recovery uses fresh state',async()=>{
 let last,fail=true;
 const model=createNetworkModel({reveal:async()=>snapshot(true),status:async()=>{if(fail)throw Error('offline');return snapshot();}},s=>last=s);
 await model.reveal();await model.refresh();assert.equal(last.error,true);assert.equal(last.snapshot,null);assert.equal(last.details,null);
 fail=false;await model.refresh();assert.equal(last.error,false);assert.equal(last.details,null);
});
test('timeout and unauthorized responses fail without retries',async()=>{
 let calls=0;const api=createNetworkApi(async(_,opts)=>{calls++;return new Promise((_,reject)=>opts.signal.addEventListener('abort',()=>reject(Error('timeout'))));},5);
 await assert.rejects(api.status());assert.equal(calls,1);
 const unauthorized=createNetworkApi(async()=>({status:403,headers:{get:()=> 'application/json'}}));
 await assert.rejects(unauthorized.reveal());
});
