// Real browser rendering against synthetic HTTP fixtures only; never a NAS acceptance test.
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {readFile, mkdir} from 'node:fs/promises';
import {createServer} from 'node:http';
import {resolve} from 'node:path';
import {fileURLToPath} from 'node:url';
const {chromium}=createRequire(resolve(process.env.AAM_TEST_UPSTREAM_ROOT,'package.json'))('playwright');
const root=fileURLToPath(new URL('../adapters/fnos/server/',import.meta.url));
const base='/app/codex-mobile-link/';
const ref='a'.repeat(64), other='b'.repeat(64);
const row=(ref,deviceType)=>({ref,deviceType,requestedAt:1700000000000,approvedAt:null,lastSeenAt:null});
let pending=[row(ref,'ios')], authorized=[{...row(other,'linux'),approvedAt:1700000001000}];
let mode='live',gate=true,fail=false,revision='c'.repeat(64),count=0,outcome='success';
const caps=()=>({list:true,approve:gate,deny:gate,revoke:gate});
const server=createServer(async(req,res)=>{
  const path=req.url.slice(base.length);
  const json=(body,status=200)=>{res.writeHead(status,{'Content-Type':'application/json','Cache-Control':'no-store'});res.end(JSON.stringify(body));};
  if(path==='dashboard-ui/logo.png'){res.writeHead(200,{'Content-Type':'image/png'});res.end(await readFile(root+'../ui/images/icon_64.png'));return;}
  if(req.url===base||/^device-ui\/(api|model|view|controller)\.mjs$/.test(path)||/^dashboard-ui\/(api|access-model|navigation|controller)\.mjs$/.test(path)||/^network-ui\/(api|model|view)\.mjs$/.test(path)||/^certificate-ui\/(api|view|alerts|controller)\.mjs$/.test(path)||path==='dashboard-ui/style.css'){
    const name=path||'index.html';res.writeHead(200,{'Content-Type':name.endsWith('mjs')?'text/javascript':name.endsWith('css')?'text/css':'text/html'});res.end(await readFile(root+name));return;
  }
  const service={service:'Codex Mobile',scheme:'https',port:3443,target:'interface_ipv6_candidates'};
  const stage={status:'normal',reason:null};
  const diagnostic={scope:'nas_local',ready:true,repairable:false,checkedAt:Date.now(),service,address:stage,
    stages:{tcp:stage,tls:stage,https:stage,websocket:stage},attempted:1,candidateCount:1,certificateFailures:0,unreadyTargets:0};
  if(path==='current')return json({url:'https://[2001:db8::1]:3443/',diagnostic});
  if(path==='api/network/v1/diagnostic')return json(diagnostic);
  if(path==='api/network/v1/status')return json({interface:'eth0',interfaces:[{name:'eth0',state:'UP',administrativeUp:true}],
    state:'normal',reason:null,checkedAt:Date.now(),lastValidAt:Date.now(),recoveredAt:null,lastChange:null,candidateCount:1,
    revealed:false,service,addresses:[{family:6,prefixLength:64,type:'global_unicast',status:'available',temporary:false,deprecated:false,candidate:true}]});
  if(path==='api/certificates/v1/status'||path==='api/certificates/v1/details')return json({checking:false,report:null});
  if(!path.startsWith('api/device-approval/v1/'))return json({},404);
  const op=path.split('/').at(-1);
  if(fail)return json({ok:false},503);
  if(op==='capabilities')return json({ok:true,mode,capabilities:caps()});
  if(op==='devices')return json({ok:true,mode,source:'persisted',runtime:'unconfirmed',observedAt:Date.now(),
    revision,pending,authorized,capabilities:caps(),push:'confirmed'});
  if(!['approve','deny','revoke'].includes(op)||req.method!=='POST')return json({},404);
  assert.equal(req.headers['x-aam-device-action'],'1');
  let data='';for await(const chunk of req)data+=chunk;
  const request=JSON.parse(data);assert.equal(request.revision,revision);count++;
  if(outcome==='unknown')return json({ok:false,outcome:'unknown'},504);
  if(outcome==='conflict')return json({ok:false,error:'state_conflict'},409);
  if(op==='approve'){const item=pending.find(r=>r.ref===request.ref);assert.ok(item);authorized.push({...item,approvedAt:Date.now()});pending=pending.filter(r=>r!==item);}
  if(op==='deny')pending=pending.filter(r=>r.ref!==request.ref);
  if(op==='revoke')authorized=authorized.filter(r=>r.ref!==request.ref);
  revision=(revision[0]==='c'?'d':'c').repeat(64);
  if(outcome==='partial')return json({ok:false,outcome,persistence:'confirmed',runtime:'confirmed',push:'pending'},503);
  return json({ok:true,outcome:'success',persistence:'confirmed',runtime:'confirmed',push:op==='approve'?'not_applicable':'confirmed'});
});
await new Promise(r=>server.listen(0,'127.0.0.1',r));
let browser;
try{
  browser=await chromium.launch(process.env.AAM_BROWSER_EXECUTABLE?{executablePath:process.env.AAM_BROWSER_EXECUTABLE}:{});
  const page=await browser.newPage({viewport:{width:1024,height:800}});
  const errors=[];page.on('pageerror',e=>errors.push(e.message));
  await page.goto('http://127.0.0.1:'+server.address().port+base);
  const button=name=>page.getByRole('button',{name,exact:true});
  const txt=(id,value)=>page.waitForFunction(([id,value])=>document.querySelector('#'+id)?.textContent.includes(value),[id,value]);
  const refresh=async()=>{await button('刷新设备').click();await page.waitForFunction(()=>document.querySelector('#device-management').getAttribute('aria-busy')==='false');};
  const output=process.env.AAM_UI_SCREENSHOT_DIR;
  await txt('device-pending-count','1');await txt('device-authorized-count','1');
  await page.waitForFunction(()=>!document.querySelector('#refresh').disabled);
  assert.equal(await page.locator('#url').inputValue(),'');
  assert.ok(!await page.locator('#url').isVisible());
  await button('查看地址').click();
  await page.waitForFunction(()=>document.querySelector('#url').value==='https://[2001:db8::1]:3443/');
  await button('网络管理').click();assert.ok(await page.locator('#url').isVisible());
  await button('隐藏地址').click();assert.equal(await page.locator('#url').inputValue(),'');
  await button('总览').click();
  assert.ok(await button('复制口令').isVisible());
  await button('设备授权').click();
  await page.waitForFunction(()=>document.querySelector('#device-management').getAttribute('aria-busy')==='false');
  for(const width of [1024,360]){
    await page.setViewportSize({width,height:800});
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    if(output){await mkdir(output,{recursive:true});await page.screenshot({path:resolve(output,'devices-'+width+'.png'),fullPage:true});}
  }
  await button('拒绝').click();await button('取消').click();await page.waitForFunction(()=>document.querySelector('#device-management').getAttribute('aria-busy')==='false');assert.equal(count,0);
  await button('批准').click();await txt('device-authorized-count','2');assert.equal(count,1);
  pending=[row(ref,'ios')];authorized=authorized.filter(r=>r.ref!==ref);await refresh();
  await button('拒绝').click();await button('确认').click();await txt('device-pending-count','0');assert.equal(count,2);
  outcome='partial';await button('撤销授权').click();await button('确认').click();await txt('device-result','待清理');assert.equal(count,3);
  pending=[row(ref,'ios')];outcome='unknown';await refresh();await button('批准').click();await txt('device-result','结果未知');assert.equal(count,4);
  outcome='conflict';await button('批准').click();await txt('device-result','重新确认');assert.equal(count,5);
  gate=false;await refresh();assert.ok(await button('批准').isDisabled());
  mode='legacy';gate=true;await refresh();await txt('device-state','原版兼容');assert.ok(await button('批准').isDisabled());
  fail=true;await refresh();await txt('device-pending-count','—');await txt('device-state','暂不可用');
  fail=false;await refresh();await txt('device-pending-count','1');assert.equal(count,5);
  assert.deepEqual(errors,[]);console.log('Browser fixture: list, actions, modes, feedback, recovery, 1024/360px layout passed');
}finally{await browser?.close();await new Promise(r=>server.close(r));}
