// P2.3: real patched store and native Socket.IO gateway. No production data,
// no real Codex CLI, no external push delivery; AF_UNIX is covered separately.
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { createRequire } from 'node:module';
import { spawnSync } from 'node:child_process';
import { once } from 'node:events';
import { existsSync, mkdtempSync, mkdirSync, readFileSync, writeFileSync, rmSync, realpathSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';

const root = realpathSync(process.env.AAM_TEST_UPSTREAM_ROOT || '/nonexistent');
assert.ok(!root.startsWith('/home/nas-codex') && !root.startsWith('/vol1/'));
for (const name of ['.env','codex.config.json','data']) assert.ok(!existsSync(join(root,name)));
const require = createRequire(join(root,'package.json'));
const { io } = require('socket.io-client');
const vapid = require('web-push').generateVAPIDKeys();
const moduleUrl = pathToFileURL(join(root,'src/auth/devices.js')).href;
const id = 'test-device-recovery-0001';
const fixture = () => {
  const dir = mkdtempSync(join(tmpdir(),'aam-p23-'));
  const data = join(dir,'d'); mkdirSync(data,{mode:0o700});
  const put = (file,rows) => writeFileSync(join(data,file+'.json'),JSON.stringify(rows),{mode:0o600});
  const get = file => JSON.parse(readFileSync(join(data,file+'.json'),'utf8'));
  put('pending-devices',[]); put('trusted-devices',[]);
  const run = code => spawnSync(process.execPath,['--input-type=module','-e',code],{
    cwd:root,env:{PATH:process.env.PATH,CODEX_DATA_DIR:data},encoding:'utf8',timeout:5000,
  });
  return {dir,data,put,get,run,close:()=>rmSync(dir,{recursive:true,force:true})};
};
const prelude = `const api=await import(${JSON.stringify(moduleUrl)}); const id=${JSON.stringify(id)};`;

test('crash between pending removal and trust write: restart never grants lost request',()=>{
  const f=fixture();
  try {
    assert.equal(f.run(prelude+'if(!api.addPendingDevice(id,{}))process.exit(2);').status,0);
    const fault=`import fs from 'node:fs'; import { syncBuiltinESMExports } from 'node:module';
      const rename=fs.renameSync; fs.renameSync=(from,to)=>{rename(from,to);if(String(to).endsWith('pending-devices.json'))process.kill(process.pid,'SIGKILL');};syncBuiltinESMExports();`;
    const crashed=f.run(fault+prelude+'api.approveDevice(id);');
    assert.equal(crashed.signal,'SIGKILL');
    assert.equal(f.run(prelude+'if(api.managementSnapshot().trusted.length||api.managementSnapshot().pending.length)process.exit(3);').status,0);
    assert.equal(f.run(prelude+'if(!api.addPendingDevice(id,{}))process.exit(4);').status,0);
    assert.equal(f.get('trusted-devices').length,0);
  } finally { f.close(); }
});

test('trust write and pending restoration both fail: reload real state, allow fresh application only',()=>{
  const f=fixture();
  try {
    assert.equal(f.run(prelude+'if(!api.addPendingDevice(id,{}))process.exit(2);').status,0);
    const fault=`import fs from 'node:fs'; import { syncBuiltinESMExports } from 'node:module';
      const rename=fs.renameSync; let writes=0; fs.renameSync=(from,to)=>{
        if(String(to).endsWith('trusted-devices.json')|| (String(to).endsWith('pending-devices.json')&&++writes>1))throw Error('injected');
        return rename(from,to);
      };syncBuiltinESMExports();`;
    const failed=f.run(fault+prelude+'if(api.approveDevice(id)||api.managementSnapshot().trusted.length||api.managementSnapshot().pending.length)process.exit(3);');
    assert.equal(failed.status,0,failed.stderr);
    assert.equal(f.run(prelude+'if(api.managementSnapshot().trusted.length||api.managementSnapshot().pending.length)process.exit(4);').status,0);
    assert.equal(f.run(prelude+'if(!api.addPendingDevice(id,{})||!api.approveDevice(id))process.exit(5);').status,0);
    const old=f.get('trusted-devices')[0].authorizationGeneration;
    assert.equal(f.run(prelude+'if(!api.denyDevice(id))process.exit(6);').status,0);
    assert.equal(f.run(prelude+'if(api.managementSnapshot().trusted.length||!api.addPendingDevice(id,{})||!api.approveDevice(id))process.exit(7);').status,0);
    assert.notEqual(f.get('trusted-devices')[0].authorizationGeneration,old);
  } finally { f.close(); }
});

async function until(fn,ms=5000){const end=Date.now()+ms;while(Date.now()<end){if(fn())return;await new Promise(r=>setTimeout(r,20));}throw Error('timeout');}
const ack=(sock,event,body)=>new Promise((resolve,reject)=>sock.timeout(3000).emit(event,body,(err,val)=>err?reject(err):resolve(val)));

test('managed native events: version-bound approval, rejection, revoke, push retry and restart generation filtering', {timeout:35000}, async ()=>{
  const f=fixture(), sockets=[];let server, http;
  const ctrl='test-native-controller-001', target='test-native-target-00001', deny='test-native-denied-00001';
  try {
    f.put('trusted-devices',[{deviceToken:ctrl,approvedAt:123}]);
    const mock=join(f.dir,'mock.mjs');writeFileSync(mock,readFileSync(join(root,'scripts/mock-codex-app-server.js')),{mode:0o700});
    for(const k of Object.keys(process.env))if(k.startsWith('CODEX_')||k.startsWith('VAPID_')||['AUTH_TOKEN','WORK_DIR','WORK_DIRS','HOST','PORT'].includes(k))delete process.env[k];
    const work=join(f.dir,'work');mkdirSync(work);
    Object.assign(process.env,{CODEX_DEVICE_ADMIN:'1',CODEX_SERVER_NO_START:'1',CODEX_DATA_DIR:f.data,CODEX_BIN:mock,WORK_DIR:work,PORT:'0',HOST:'127.0.0.1',AUTH_TOKEN:'synthetic-registration-only',CODEX_ALLOWED_ORIGINS:'https://codex.example.invalid',CODEX_TRUSTED_PROXY_IPS:'127.0.0.1',VAPID_PUBLIC_KEY:vapid.publicKey,VAPID_PRIVATE_KEY:vapid.privateKey,VAPID_SUBJECT:'mailto:test@example.invalid'});
    server=await import(pathToFileURL(join(root,'server.js')).href);
    const start=async()=>{http=server.startServer();await once(http,'listening');return 'http://127.0.0.1:'+http.address().port;};
    let url=await start();
    async function connect(token,approved=false){
      const res=await fetch(url+'/auth/session',{method:'POST',headers:{'x-auth-token':process.env.AUTH_TOKEN,'x-device-token':token,'x-forwarded-proto':'https'}});
      assert.equal(res.status,201);
      const opts={forceNew:true,reconnection:false,transports:['websocket'],auth:{deviceToken:token},extraHeaders:{Cookie:res.headers.get('set-cookie').split(';')[0],Origin:'https://codex.example.invalid','x-forwarded-proto':'https'}};
      const sock=io(url,opts),events=[];sockets.push(sock);sock.on('agent:event',e=>events.push(e));
      await once(sock,'connect');
      await until(()=>events.some(e=>approved?e.type==='init':e.type==='device_status'&&e.payload.status==='pending'));
      return {sock,events,opts};
    }
    const controller=await connect(ctrl,true), first=await connect(target);
    const pending=()=>controller.events.filter(e=>e.type==='pending_devices').at(-1)?.payload;
    await until(()=>pending()?.devices.some(x=>x.deviceId===target&&x.ref));
    let state=pending(), row=state.devices.find(x=>x.deviceId===target);
    assert.equal((await ack(controller.sock,'user:approveDevice',{deviceId:target})).error,'invalid_request');
    const approve={ref:row.ref,revision:state.revision};
    assert.equal((await ack(controller.sock,'user:approveDevice',approve)).ok,true);
    await until(()=>first.events.some(e=>e.type==='device_status'&&e.payload.status==='approved'));
    assert.equal((await ack(controller.sock,'user:approveDevice',approve)).error,'state_conflict');
    const den=await connect(deny);
    await until(()=>pending()?.devices.some(x=>x.deviceId===deny));
    state=pending();row=state.devices.find(x=>x.deviceId===deny);
    assert.equal((await ack(controller.sock,'user:denyDevice',{ref:row.ref,revision:state.revision})).ok,true);
    await until(()=>!den.sock.connected);
    assert.ok(den.events.some(e=>e.type==='device_status'&&e.payload.status==='denied'));
    const issued=await fetch(url+'/auth/session',{method:'POST',headers:{'x-auth-token':process.env.AUTH_TOKEN,'x-device-token':target,'x-forwarded-proto':'https'}});
    const secret=(await issued.json()).deviceSecret;assert.ok(secret);
    const subscribe=await fetch(url+'/push/subscribe',{method:'POST',headers:{'content-type':'application/json','x-auth-token':process.env.AUTH_TOKEN,'x-device-token':target,'x-forwarded-proto':'https'},body:JSON.stringify({endpoint:'https://push.example.invalid/test',keys:{p256dh:'test-public',auth:'test-auth'}})});
    assert.equal(subscribe.status,200);
    const oldPush=f.get('push-subscriptions');assert.equal(oldPush.length,1);
    const trusted=await ack(controller.sock,'devices:list',{});
    row=trusted.devices.find(x=>x.deviceRef===target.slice(0,16));assert.ok(row.ref);
    const pushTmp=join(f.data,'push-subscriptions.json.tmp');mkdirSync(pushTmp);
    const result=await ack(controller.sock,'devices:revoke',{ref:row.ref,revision:trusted.revision});
    assert.equal(result.ok,false);assert.equal(result.outcome,'partial');assert.equal(result.persistence,'confirmed');assert.equal(result.runtime,'confirmed');assert.equal(result.push,'pending');
    assert.equal(f.get('trusted-devices').some(x=>x.deviceToken===target),false);
    assert.equal(f.get('push-subscriptions').length,1);
    await until(()=>!first.sock.connected);
    const replay=await fetch(url+'/auth/session',{method:'POST',headers:{'x-device-secret':secret,'x-device-token':target,'x-forwarded-proto':'https'}});
    assert.equal(replay.status,401);
    const oldSession=io(url,first.opts);sockets.push(oldSession);
    let replayState;oldSession.once('connect',()=>replayState='connected');oldSession.once('connect_error',()=>replayState='rejected');
    await until(()=>replayState!==undefined);assert.equal(replayState,'rejected');
    rmSync(pushTmp,{recursive:true});
    await until(()=>f.get('push-subscriptions').length===0);
    // Recreate the stale disk state in the disposable fixture to represent a
    // crash between grant removal and push cleanup. Fresh trust has a new generation.
    sockets.forEach(s=>s.disconnect());await new Promise(r=>server.stopServer(r));
    f.put('push-subscriptions',oldPush);
    const newGrant=f.run(`const api=await import(${JSON.stringify(moduleUrl)});if(!api.addPendingDevice(${JSON.stringify(target)}, {})||!api.approveDevice(${JSON.stringify(target)}))process.exit(2);`);
    assert.equal(newGrant.status,0,newGrant.stderr);
    url=await start();
    assert.deepEqual(f.get('push-subscriptions'),[]);
    assert.notEqual(f.get('trusted-devices').find(x=>x.deviceToken===target).authorizationGeneration,oldPush[0].authorizationGeneration);
  } finally {
    sockets.forEach(s=>s.disconnect());
    if(server) await new Promise(r=>server.stopServer(r));
    f.close();
  }
});
