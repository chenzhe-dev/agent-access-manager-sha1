// Opt-in integration test. Pass an isolated, dependency-installed upstream
// checkout, never a NAS checkout. No real Codex CLI or production data.
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { once } from 'node:events';
import { spawnSync, execFile } from 'node:child_process';
import { createRequire } from 'node:module';
import { test } from 'node:test';
import { existsSync, mkdtempSync, mkdirSync, readFileSync, writeFileSync, rmSync, realpathSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, dirname } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const root = realpathSync(process.env.AAM_TEST_UPSTREAM_ROOT || '/nonexistent');
assert.ok(!root.startsWith('/home/nas-codex') && !root.startsWith('/vol1/'));
for (const name of ['.env', 'codex.config.json', 'data']) assert.ok(!existsSync(join(root, name)), 'use clean checkout without runtime data');
const { io } = createRequire(join(root, 'package.json'))('socket.io-client');
const bridge = join(dirname(fileURLToPath(import.meta.url)), '../adapters/fnos/device/device-query.mjs');
const a = 'device-test-aaaaaaaaaaaaaaaa', b = 'device-test-bbbbbbbbbbbbbbbb';
const fixture = () => {
  const dir = mkdtempSync(join(tmpdir(), 'aam-p2-'));
  const data = join(dir, 'data');
  mkdirSync(data, { mode: 0o700 });
  const put = (name, value) => writeFileSync(join(data, name + '-devices.json'), JSON.stringify(value), { mode: 0o600 });
  const get = name => JSON.parse(readFileSync(join(data, name + '-devices.json'), 'utf8'));
  put('pending', []); put('trusted', []);
  const env = { PATH: process.env.PATH, CODEX_DATA_DIR: data };
  const run = (args, opts = {}) => spawnSync(process.execPath, args, { cwd: root, env, encoding: 'utf8', timeout: 5000, ...opts });
  const cli = (...args) => run([join(root, 'scripts/device.js'), ...args]);
  return { dir, data, put, get, env, run, cli, close: () => rmSync(dir, { recursive: true, force: true }) };
};
const pending = id => ({ deviceToken: id, ts: 123, userAgent: 'Android test-only', ip: '192.0.2.1' });

async function until(predicate, ms=3000) {
  const end = Date.now()+ms;
  while (Date.now()<end) {
    if (predicate()) return;
    await new Promise(r=>setTimeout(r,20));
  }
  throw Error('condition timeout');
}

test('actual patched storage: duplicate approval preserves credential, failed pending save cannot grant trust, writer lock', async () => {
  const f = fixture();
  const before = process.env.CODEX_DATA_DIR;
  process.env.CODEX_DATA_DIR = f.data;
  try {
    const devices = await import(pathToFileURL(join(root,'src/auth/devices.js')).href);
    const { lockDeviceWriter } = await import(pathToFileURL(join(root,'src/auth/device-admin.js')).href);
    const release = lockDeviceWriter(f.data);
    try {
      const code = 'import {lockDeviceWriter} from '+JSON.stringify(pathToFileURL(join(root,'src/auth/device-admin.js')).href)+'; lockDeviceWriter(process.env.CODEX_DATA_DIR);';
      assert.notEqual(f.run(['--input-type=module','-e',code]).status,0);
    } finally { release(); }
    assert.equal(devices.addPendingDevice(a,{}),true);
    assert.equal(devices.approveDevice(a),true);
    assert.ok(devices.issueDeviceSecret(a));
    const record = f.get('trusted')[0];
    assert.ok(record.secretHash);
    assert.equal(devices.approveDevice(a),false);
    assert.equal(f.get('trusted')[0].secretHash,record.secretHash);
    assert.equal(devices.addPendingDevice(b,{}),true);
    const tmp = join(f.data,'pending-devices.json.tmp');
    mkdirSync(tmp);
    assert.equal(devices.approveDevice(b),false);
    assert.deepEqual(f.get('trusted'),[record]);
    assert.equal(f.get('pending').length,1);
    rmSync(tmp,{recursive:true});
    assert.equal(devices.approveDevice(b),true);
    assert.equal(f.get('trusted').length,2);
    rmSync(join(f.data,'pending-devices.json'));
    assert.throws(()=>devices.managementSnapshot());
  } finally {
    if (before === undefined) delete process.env.CODEX_DATA_DIR; else process.env.CODEX_DATA_DIR = before;
    f.close();
  }
});

test('patched real gateway: management and CLI state, live approval, deny, revoke, stale and persistence failures', { timeout: 25000 }, async () => {
  const f = fixture();
  const sockets = [];
  let server;
  try {
    const mock = join(f.dir, 'mock.mjs');
    writeFileSync(mock, readFileSync(join(root, 'scripts/mock-codex-app-server.js')), { mode: 0o700 });
    // Only the test fixture environment reaches the gateway.
    for (const key of Object.keys(process.env)) if (key.startsWith('CODEX_') || key.startsWith('VAPID_') || ['AUTH_TOKEN','WORK_DIR','WORK_DIRS','HOST','PORT'].includes(key)) delete process.env[key];
    const work = join(f.dir,'work'); mkdirSync(work);
    Object.assign(process.env, {
      CODEX_DEVICE_ADMIN:'1', CODEX_SERVER_NO_START:'1', CODEX_DATA_DIR:f.data, CODEX_BIN:mock,
      WORK_DIR:work, PORT:'0', HOST:'127.0.0.1', AUTH_TOKEN:'test-only-registration-token',
      CODEX_ALLOWED_ORIGINS:'https://codex.example.invalid', CODEX_TRUSTED_PROXY_IPS:'127.0.0.1',
    });
    server = await import(pathToFileURL(join(root,'server.js')).href);
    const http = server.startServer();
    await once(http,'listening');
    const url = 'http://127.0.0.1:' + http.address().port;
    async function connect(id) {
      const res = await fetch(url+'/auth/session', { method:'POST', headers:{
        'x-auth-token':process.env.AUTH_TOKEN,'x-device-token':id,'x-forwarded-proto':'https',
      }});
      assert.equal(res.status,201);
      const opts = {forceNew:true,reconnection:false,transports:['websocket'],auth:{deviceToken:id},
        extraHeaders:{Cookie:res.headers.get('set-cookie').split(';')[0],Origin:'https://codex.example.invalid','x-forwarded-proto':'https'}};
      const sock = io(url,opts); sockets.push(sock);
      const events=[]; sock.on('agent:event',e=>events.push(e));
      await once(sock,'connect');
      await until(()=>events.some(e=>e.type==='device_status'&&e.payload.status==='pending'));
      return {sock,events,opts};
    }

    const { requestDeviceAdmin, lockDeviceWriter } = await import(pathToFileURL(join(root, 'src/auth/device-admin.js')).href);
    const request = body => requestDeviceAdmin(f.data, body);
    const list = () => request({action:'list'});
    const op = (action, state, row) => ({action, revision:state.revision, ref:row.ref});
    const cli = (...args) => new Promise(resolve => execFile(process.execPath, [join(root,'scripts/device.js'), ...args], {env:f.env, cwd:root, timeout:6000}, (err, stdout, stderr)=>resolve({err,stdout,stderr})));
    const first = await connect(a);
    let state = await list();
    assert.equal(state.ok,true,JSON.stringify(state));
    assert.equal(state.pending.length,1);
    assert.ok(!JSON.stringify(state).includes(a));
    let approve = op('approve',state,state.pending[0]);
    assert.equal((await request(approve)).ok,true);
    await until(()=>first.events.some(e=>e.type==='device_status'&&e.payload.status==='approved'));
    assert.equal(f.get('trusted')[0].deviceToken,a);
    assert.equal((await request(approve)).error,'state_conflict');
    const second = await connect(b);
    state = await list();
    assert.equal((await request(op('revoke',state,state.pending[0]))).error,'state_conflict');
    assert.equal((await request(op('deny',state,state.authorized[0]))).error,'state_conflict');
    assert.equal((await request(op('deny',state,state.pending[0]))).ok,true);
    await until(()=>!second.sock.connected);
    assert.ok(second.events.some(e=>e.type==='device_status'&&e.payload.status==='denied'));
    assert.deepEqual(f.get('pending'),[]);
    assert.equal(first.sock.connected,true);
    const third = await connect(b);
    state = await list();
    const tmp = join(f.data,'pending-devices.json.tmp');
    mkdirSync(tmp);
    let result = await request(op('approve',state,state.pending[0]));
    assert.equal(result.ok,false);
    assert.equal(f.get('trusted').length,1);
    assert.equal(f.get('pending').length,1);
    rmSync(tmp,{recursive:true});
    state = await list();
    const trustTmp = join(f.data,'trusted-devices.json.tmp');
    mkdirSync(trustTmp);
    result = await request(op('approve',state,state.pending[0]));
    assert.equal(result.ok,false);
    assert.equal(f.get('trusted').length,1);
    assert.equal(f.get('pending').length,1);
    rmSync(trustTmp,{recursive:true});
    state = await list();
    const race = await Promise.all([request(op('approve',state,state.pending[0])),cli('approve',b)]);
    assert.equal(Number(race[0].ok)+Number(!race[1].err),1);
    await until(()=>third.events.some(e=>e.type==='device_status'&&e.payload.status==='approved'));
    assert.equal(f.get('trusted').length,2);
    assert.throws(()=>lockDeviceWriter(f.data));
    state = await list();
    const cliState = await request({action:'list',cli:true});
    const aRef = cliState.authorized.find(row=>row.deviceToken===a).ref;
    assert.equal((await request(op('revoke',state,state.authorized.find(row=>row.ref===aRef)))).ok,true);
    await until(()=>!first.sock.connected);
    assert.equal(third.sock.connected,true);
    assert.equal(f.get('trusted').length,1);
    const replay=io(url,first.opts); sockets.push(replay);
    let replayResult; replay.once('connect',()=>replayResult='connected'); replay.once('connect_error',()=>replayResult='rejected');
    await until(()=>replayResult!==undefined);
    assert.equal(replayResult,'rejected');
    assert.equal((await request({action:'list',path:'/tmp'})).error,'invalid_request');
  } finally {
    sockets.forEach(sock=>sock.disconnect());
    if(server) await new Promise(resolve=>server.stopServer(resolve));
    f.close();
  }
});
