import test from 'node:test';
import assert from 'node:assert/strict';
import {createAccessApi} from '../adapters/fnos/server/dashboard-ui/api.mjs';
import {createAccessModel} from '../adapters/fnos/server/dashboard-ui/access-model.mjs';
import {createNavigation} from '../adapters/fnos/server/dashboard-ui/navigation.mjs';
const first='https://[2001:db8::1]:3443/', second='https://[2001:db8::2]:3443/';
const phase={status:'normal',reason:null};
const diagnostic={scope:'nas_local',ready:true,repairable:false,checkedAt:123,service:{service:'Codex Mobile',scheme:'https',port:3443,target:'interface_ipv6_candidates'},address:phase,stages:{tcp:phase,tls:phase,https:phase,websocket:phase},attempted:1,certificateFailures:0,unreadyTargets:0,candidateCount:1};
function harness(check, repair=async()=>true){
  let state;const model=createAccessModel({check,repair},s=>state=s,async()=>{});
  return {model,state:()=>state};
}
test('initial health check is read only, never reveals address; every view fetches latest',async()=>{
  let reads=0,repairs=0;
  const h=harness(async()=>({url:++reads===1?first:second}),async()=>{repairs++;});
  await h.model.check();assert.equal(h.state().url,null);assert.equal(h.state().health,'ready');
  await h.model.view();assert.equal(h.state().url,second);h.model.hide();assert.equal(h.state().url,null);
  await h.model.view();assert.equal(reads,3);assert.equal(repairs,0);
});
test('clear previously displayed URL before request and on failed or malformed read',async()=>{
  let next={url:first};
  const h=harness(async()=>{if(next instanceof Error)throw next;return next;});
  await h.model.view();assert.equal(h.state().url,first);
  next={error:'未就绪',repairable:true};const pending=h.model.view();
  assert.equal(h.state().url,null);await pending;
  assert.equal(h.state().health,'unready');assert.equal(h.state().repairable,true);
  next=Error('offline');await h.model.view();assert.equal(h.state().url,null);assert.equal(h.state().health,'error');
});
test('hide during pending view prevents late disclosure, overlapping requests are blocked',async()=>{
  let finish,reads=0;
  const h=harness(()=>{reads++;return new Promise(resolve=>finish=resolve);});
  const pending=h.model.view();h.model.hide();await h.model.view();finish({url:first});await pending;
  assert.equal(h.state().url,null);assert.equal(h.state().health,'ready');assert.equal(reads,1);
});
test('explicit repair only: bounded polling, no URL disclosure, failures differentiated',async()=>{
  let reads=0,repairs=0;const h=harness(async()=>++reads<3?{error:'未就绪',repairable:true}:{url:first},async()=>{repairs++;return true;});
  await h.model.check();assert.equal(repairs,0);
  await h.model.repair();assert.equal(repairs,1);assert.equal(reads,3);assert.equal(h.state().url,null);assert.equal(h.state().health,'ready');
  const failed=harness(async()=>({error:'未就绪',repairable:true}),async()=>false);
  await failed.model.repair();assert.match(failed.state().detail,/未接受/);assert.equal(failed.state().url,null);
  let tries=0;const stuck=harness(async()=>{tries++;return {error:'未就绪',repairable:true};});
  await stuck.model.repair();assert.equal(tries,21);assert.equal(stuck.state().health,'unready');
});
test('same origin no cache, token/repair explicit POST header, reject unsafe URL and unauthorized response',async()=>{
  const calls=[];let response={status:200,ok:true,headers:{get:()=> 'application/json'},json:async()=>diagnostic};
  const api=createAccessApi(async(path,options)=>{calls.push([path,options]);return response;});
  const checked=await api.check();assert.equal(checked.ready,true);assert.equal(checked.url,undefined);
  assert.match(calls[0][0],/diagnostic$/);
  response={...response,json:async()=>({url:first,diagnostic})};
  assert.equal((await api.check(true)).url,first);
  assert.match(calls[1][0],/current$/);
  response={...response,json:async()=>({url:'javascript:alert(1)',diagnostic})};await assert.rejects(api.check(true));
  response={...response,status:403};await assert.rejects(api.check());
  response={status:202};assert.equal(await api.repair(),true);
  response={status:200,ok:true,headers:{get:()=> 'text/plain'},text:async()=> 'test-only'};assert.equal(await api.token(),'test-only');
  assert.ok(calls.every(([path,o])=>path.startsWith('/app/codex-mobile-link/')&&o.cache==='no-store'&&o.credentials==='same-origin'&&o.redirect==='error'));
  assert.ok(calls.slice(-2).every(([,o])=>o.method==='POST'&&o.headers['X-Codex-Link-Repair']==='1'));
});
test('request timeout aborts; no automatic retry',async()=>{
  let calls=0;const api=createAccessApi(async(_,opts)=>{calls++;return new Promise((_,reject)=>opts.signal.addEventListener('abort',()=>reject(Error('timeout'))));},5);
  await assert.rejects(api.check());assert.equal(calls,1);
});
test('navigation selects only supported panels, reuses address card and notifies on changes',()=>{
  function element(dataset){return {dataset,hidden:false,attrs:{},setAttribute(k,v){this.attrs[k]=v;},removeAttribute(k){delete this.attrs[k];},addEventListener(_,fn){this.click=fn;},append(child){child.parent=this;}};}
  const pages=['overview','devices','network','certificates','settings'], buttons=pages.map(page=>element({page})), panels=pages.map(panel=>element({panel}));
  const card=element({}),overview=element({}),network=element({}),go=element({go:'devices'}),changes=[];
  const root={querySelectorAll:s=>s==='[data-page]'?buttons:s==='[data-panel]'?panels:[go],
    querySelector:s=>({'#address-card':card,'#overview-access':overview,'#network-access':network})[s]};
  const nav=createNavigation(root,page=>changes.push(page));nav.select('overview');
  buttons[2].click();assert.equal(card.parent,network);assert.equal(panels[2].hidden,false);
  assert.ok(panels.filter((_,i)=>i!==2).every(p=>p.hidden));assert.equal(buttons[2].attrs['aria-current'],'page');
  go.click();assert.equal(panels[1].hidden,false);assert.equal(nav.select('missing'),false);
  nav.select('overview');assert.equal(card.parent,overview);assert.deepEqual(changes,['overview','network','devices','overview']);
});
