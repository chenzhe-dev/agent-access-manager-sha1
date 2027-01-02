// Pinned patched source only; synthetic browser storage and isolated real
// device store / HTTP / Socket.IO. No browser, NAS or real device credentials.
import test from 'node:test';
import assert from 'node:assert/strict';
import { once } from 'node:events';
import { createRequire } from 'node:module';
import { spawnSync } from 'node:child_process';
import { realpathSync, existsSync, mkdtempSync, mkdirSync, writeFileSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';

const root=realpathSync(process.env.AAM_TEST_UPSTREAM_ROOT||'/nonexistent');
assert.ok(!root.startsWith('/home/nas-codex')&&!root.startsWith('/vol1/'));
for(const name of ['.env','codex.config.json','data'])assert.ok(!existsSync(join(root,name)));
const url=name=>pathToFileURL(join(root,name)).href;
const {createDeviceSession}=await import(url('public/js/util/device-session.js'));
const {browserType,noteKey,createDeviceProtocol}=await import(url('src/auth/device-admin.js'));
const id='device-fixture-aaaaaaaaaaaa', other='device-fixture-bbbbbbbbbbbb';
const storage=()=>{const data=new Map();return {getItem:k=>data.get(k)||null,setItem:(k,v)=>data.set(k,v)};};

test('pending enrollment obtains first credential only after approval, then renews using secret',async()=>{
 const store=storage(),calls=[];
 let approved=false;
 const fetcher=async(_,opts)=>{
   calls.push(opts.headers);
   if(opts.headers['x-device-secret']) return {ok:true,json:async()=>({ok:true})};
   return {ok:true,json:async()=>approved?{ok:true,deviceSecret:'synthetic-secret'}:{ok:true}};
 };
 const session=createDeviceSession({storage:store,deviceToken:id,fetcher});
 await session.establish('synthetic-enrollment');
 assert.equal(store.getItem('codex_device_secret'),null);
 approved=true;
 assert.equal(await session.approved(),true);
 assert.equal(calls[1]['x-device-enrollment-initial'],'1');
 assert.equal(store.getItem('codex_device_secret'),'synthetic-secret');
 assert.equal(await session.recover(),true);
 assert.equal(calls[2]['x-device-secret'],'synthetic-secret');
 assert.equal(calls[2]['x-auth-token'],undefined);
 assert.ok(calls.every(c=>c['x-device-token']===id));
 assert.equal(await session.recover(),false);
 session.connected();
 assert.equal(await session.recover(),true);
 session.clearPending();
});

test('expired/denied enrollment, revoked secret and independent client never auto-approve',async()=>{
 const store=storage();let now=0,calls=0;
 const session=createDeviceSession({storage:store,deviceToken:id,now:()=>now,
   fetcher:async()=>{calls++;return {ok:true,json:async()=>({ok:true})};}});
 await session.establish('synthetic-enrollment');now=300001;
 assert.equal(await session.approved(),false);assert.equal(calls,1);
 await session.establish('synthetic-enrollment');session.clearPending();
 assert.equal(await session.approved(),false);
 assert.equal(await session.recover(),false);
 store.setItem('codex_device_secret','revoked');
 const revoked=createDeviceSession({storage:store,deviceToken:id,fetcher:async()=>({ok:false,status:401})});
 assert.equal(await revoked.recover(),false);
 assert.equal(await revoked.recover(),false);
 const otherClient=createDeviceSession({storage:storage(),deviceToken:other,fetcher:async()=>{throw Error('must not call');}});
 assert.equal(await otherClient.recover(),false);
});

test('coarse UA projection and grant keys stable across protocol restarts, not across regrant',()=>{
 for(const [ua,name] of [['Mozilla Chrome/120 Safari/537 Edg/120','edge'],['Mozilla CriOS/120 Safari/537','chrome'],
 ['Mozilla Version/17.1 Safari/605','safari'],['Mozilla FxiOS/123','firefox'],['Mozilla Chrome/120 OPR/99','opera'],
 ['Mozilla Android SamsungBrowser/20 Chrome/120','samsung'],['Mozilla Android; wv) Chrome/120','unknown'],['','unknown']])
   assert.equal(browserType(ua),name);
 const record={deviceToken:id,approvedAt:123,lastSeenAt:456,userAgent:'Mozilla Firefox/119',authorizationGeneration:'a'.repeat(32)};
 const snapshot=()=>({generation:1,pending:[],trusted:[record]});
 const make=()=>createDeviceProtocol({snapshot,mutate:()=>{throw Error('not called');},pushStatus:()=> 'confirmed'});
 const a=make().dispatch({action:'list'}), b=make().dispatch({action:'list'});
 assert.notEqual(a.authorized[0].ref,b.authorized[0].ref);
 assert.equal(a.authorized[0].noteKey,b.authorized[0].noteKey);
 assert.equal(a.authorized[0].browserType,'firefox');
 assert.ok(!JSON.stringify(a).includes(id));
 assert.equal(noteKey({...record,lastSeenAt:999,secretHash:'c'.repeat(64)}),a.authorized[0].noteKey);
 assert.notEqual(noteKey({...record,authorizationGeneration:'b'.repeat(32)}),a.authorized[0].noteKey);
 assert.notEqual(noteKey({...record,deviceToken:other}),a.authorized[0].noteKey);
 assert.equal(noteKey({deviceToken:id}),null);
 assert.ok(noteKey({deviceToken:id,approvedAt:1,secretHash:'a'.repeat(64)}));
});

test('real pinned storage and loopback auth: reconnect preserves pending, first-only does not rotate, restart and revoke', {timeout:20000}, async()=>{
 const dir=mkdtempSync(join(tmpdir(),'aam-identity-')),data=join(dir,'data'),work=join(dir,'work');
 mkdirSync(data,{mode:0o700});mkdirSync(work);
 for(const name of ['pending','trusted'])writeFileSync(join(data,name+'-devices.json'),'[]',{mode:0o600});
 const mock=join(dir,'mock.mjs');writeFileSync(mock,readFileSync(join(root,'scripts/mock-codex-app-server.js')),{mode:0o700});
 for(const key of Object.keys(process.env))if(key.startsWith('CODEX_')||key.startsWith('VAPID_')||['AUTH_TOKEN','WORK_DIR','WORK_DIRS','HOST','PORT'].includes(key))delete process.env[key];
 Object.assign(process.env,{CODEX_DEVICE_ADMIN:'1',CODEX_SERVER_NO_START:'1',CODEX_DATA_DIR:data,CODEX_BIN:mock,WORK_DIR:work,PORT:'0',HOST:'127.0.0.1',AUTH_TOKEN:'test-only-enrollment',CODEX_ALLOWED_ORIGINS:'https://codex.example.invalid',CODEX_TRUSTED_PROXY_IPS:'127.0.0.1'});
 const devices=await import(url('src/auth/devices.js'));
 const server=await import(url('server.js'));
 const {io}=createRequire(join(root,'package.json'))('socket.io-client');
 const sockets=[];
 let base;
 async function start(){const http=server.startServer();await once(http,'listening');base='http://127.0.0.1:'+http.address().port;}
 async function login(device,headers){return fetch(base+'/auth/session',{method:'POST',headers:{'x-device-token':device,'x-forwarded-proto':'https',...headers}});}
 async function connect(device,cookie){
   const s=io(base,{forceNew:true,reconnection:false,transports:['websocket'],auth:{deviceToken:device},extraHeaders:{Cookie:cookie,Origin:'https://codex.example.invalid','x-forwarded-proto':'https'}});
   sockets.push(s);await once(s,'connect');return s;
 }
 const enroll={'x-auth-token':process.env.AUTH_TOKEN};
 const cookie=res=>res.headers.get('set-cookie').split(';')[0];
 try{
   await start();
   const initial=await login(id,enroll);assert.equal(initial.status,201);
   assert.equal((await initial.json()).deviceSecret,undefined);
   const first=await connect(id,cookie(initial));
   const pending=devices.getPendingDevices()[0];assert.equal(pending.deviceToken,id);
   first.disconnect();
   const second=await connect(id,cookie(await login(id,enroll)));
   assert.deepEqual(devices.getPendingDevices(),[pending]);
   const third=await connect(other,cookie(await login(other,enroll)));
   assert.equal(devices.getPendingDevices().length,2);
   second.disconnect();third.disconnect();
   // Fixture setup uses the real store, not a fake authorization list. Full
   // management socket / online unlock is covered in upstream-device-admin.
   assert.equal(devices.approveDevice(id),true);
   const issued=await login(id,{...enroll,'x-device-enrollment-initial':'1'});
   const secret=(await issued.json()).deviceSecret;assert.ok(secret);
   const original=devices.getTrustedDevices()[0];
   const duplicate=await login(id,{...enroll,'x-device-enrollment-initial':'1'});
   assert.equal((await duplicate.json()).deviceSecret,undefined);
   assert.equal(devices.getTrustedDevices()[0].secretHash,original.secretHash);
   const child=spawnSync(process.execPath,['--input-type=module','-e',
      'import {verifyDeviceSecret,isDeviceTrusted} from '+JSON.stringify(url('src/auth/devices.js'))+'; process.exit(verifyDeviceSecret(process.argv[1],process.argv[2])&&isDeviceTrusted(process.argv[1])?0:1);',id,secret],
      {cwd:root,env:{PATH:process.env.PATH,CODEX_DATA_DIR:data},stdio:'ignore'});
   assert.equal(child.status,0);
   await new Promise(resolve=>server.stopServer(resolve));await start();
   const resumed=await login(id,{'x-device-secret':secret});assert.equal(resumed.status,201);
   const connected=await connect(id,cookie(resumed));connected.disconnect();
   assert.equal(devices.getPendingDevices().some(r=>r.deviceToken===id),false);
   assert.equal(devices.denyDevice(id),true);
   assert.equal((await login(id,{'x-device-secret':secret})).status,401);
   const newRequest=await login(id,enroll);assert.equal((await newRequest.json()).deviceSecret,undefined);
   const reapplied=await connect(id,cookie(newRequest));reapplied.disconnect();
   assert.equal(devices.isDeviceTrusted(id),false);
   assert.notEqual(devices.getPendingDevices().find(r=>r.deviceToken===id).requestGeneration,pending.requestGeneration);
 }finally{
   sockets.forEach(s=>s.disconnect());
   await new Promise(resolve=>server.stopServer(resolve));rmSync(dir,{recursive:true,force:true});
 }
});
