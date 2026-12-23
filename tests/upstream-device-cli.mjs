// Opt-in integration test. Pass an isolated, dependency-installed upstream
// checkout, never a NAS checkout. No real Codex CLI or production data.
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { once } from 'node:events';
import { spawnSync } from 'node:child_process';
import { createRequire } from 'node:module';
import { test } from 'node:test';
import { existsSync, mkdtempSync, mkdirSync, readFileSync, writeFileSync, rmSync, realpathSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, dirname } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const root = realpathSync(process.env.AAM_TEST_UPSTREAM_ROOT || '/nonexistent');
assert.ok(!root.startsWith('/home/nas-codex') && !root.startsWith('/vol1/'));
for (const name of ['.env', 'codex.config.json', 'data']) assert.ok(!existsSync(join(root, name)), 'use clean checkout without runtime data');
const hashes = {
  'scripts/device.js': 'e7c679cd6c962d31b9df9dc720c0e5ca667bd8c1e73a400c390cb16c9354f26a',
  'src/auth/devices.js': '6f6b0b218fc61a7be6ad681c781930766a960c7924839ddfcb0cb730c95ae2fd',
  'src/shared/data-dir.js': 'cf1571b7b3ed846f0afe238e219fd76e9d98a9de597c7726dea26c59f45c1d7f',
  'src/files/file-security.js': '10230e5efd2c036f425a1ea3bed31279500b9be0b56b74db4c198067a5696e8e',
  'server.js': 'b0e72c79cf7bf2f498365bb0b966f16c91ca8bda14aa42596f4bb6a32dbae7b7',
};
for (const [name, hash] of Object.entries(hashes)) assert.equal(createHash('sha256').update(readFileSync(join(root, name))).digest('hex'), hash);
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

test('real CLI list, approve, deny, revoke; repeated approval loses existing secret hash', () => {
  const f = fixture();
  try {
    f.put('pending', [pending(a), pending(b)]);
    assert.match(f.cli('list').stdout, new RegExp(a));
    assert.equal(f.cli('approve', a).status, 0);
    assert.equal(f.get('trusted')[0].deviceToken, a);
    assert.deepEqual(f.get('pending').map(x => x.deviceToken), [b]);
    const old = { ...f.get('trusted')[0], secretHash: 'test-only-hash' };
    f.put('trusted', [old]);
    assert.equal(f.cli('approve', a).status, 0);
    assert.equal(f.get('trusted')[0].secretHash, null);
    assert.equal(f.cli('deny', b).status, 0);
    assert.deepEqual(f.get('pending'), []);
    assert.equal(f.cli('deny', a).status, 0);
    assert.deepEqual(f.get('trusted'), []);
  } finally { f.close(); }
});

test('real query bridge sanitizes output and rejects corrupt, absent, overlapping or oversized state', () => {
  const f = fixture();
  try {
    f.put('pending', [pending(a)]);
    f.put('trusted', [{ deviceToken: b, secretHash: 'test-only-hash', userAgent: 'secret test-only' }]);
    const query = () => JSON.parse(f.run([bridge, root], { input: 'a'.repeat(64) }).stdout);
    const answer = query();
    assert.equal(answer.pending[0].deviceType, 'android');
    assert.equal(answer.authorized.length, 1);
    assert.ok(!JSON.stringify(answer).includes(a) && !JSON.stringify(answer).includes(b) &&
      !JSON.stringify(answer).includes('test-only') && !JSON.stringify(answer).includes('192.0.2.1'));
    assert.equal(query().revision, answer.revision);
    f.put('pending', [pending(b)]);
    assert.equal(query().error, 'state_unavailable');
    writeFileSync(join(f.data, 'pending-devices.json'), '{');
    assert.equal(query().error, 'state_unavailable');
    writeFileSync(join(f.data, 'pending-devices.json'), ' '.repeat(1024 * 1024 + 1));
    assert.equal(query().error, 'state_unavailable');
    rmSync(join(f.data, 'pending-devices.json'));
    assert.equal(query().error, 'state_unavailable');
    f.put('pending', []);
    assert.equal(query().pending.length, 0);
  } finally { f.close(); }
});

test('deterministic competing writers lose a previously successful approval', () => {
  const f = fixture();
  try {
    f.put('pending', [pending(a), pending(b)]);
    // Inject a process scheduling interleaving, not a replacement auth store.
    // The parent has already loaded its trust snapshot; child runs real CLI.
    const code = `
      import fs from 'node:fs'; import { syncBuiltinESMExports } from 'node:module';
      import { spawnSync } from 'node:child_process'; import assert from 'node:assert/strict';
      const api = await import(${JSON.stringify(pathToFileURL(join(root, 'src/auth/devices.js')).href)});
      const open = fs.openSync; let triggered = false;
      fs.openSync = function(path, ...args) {
        if (!triggered && String(path).endsWith('trusted-devices.json.tmp')) {
          triggered = true;
          const child = spawnSync(process.execPath, [${JSON.stringify(join(root, 'scripts/device.js'))}, 'approve', ${JSON.stringify(b)}], {env:process.env});
          assert.equal(child.status,0);
        }
        return open.call(fs,path,...args);
      }; syncBuiltinESMExports();
      assert.equal(api.approveDevice(${JSON.stringify(a)}), true); assert.ok(triggered);
    `;
    const child = f.run(['--input-type=module', '-e', code]);
    assert.equal(child.status, 0, child.stderr);
    assert.deepEqual(f.get('trusted').map(x => x.deviceToken), [a]);
    assert.deepEqual(f.get('pending'), []); // B's successful grant disappeared.
  } finally { f.close(); }
});

test('real CLI can report success despite pending persistence failure', () => {
  const f = fixture();
  try {
    f.put('pending', [pending(a)]);
    const preload = join(f.dir, 'fault.mjs');
    writeFileSync(preload, `import fs from 'node:fs'; import { syncBuiltinESMExports } from 'node:module';
      const rename = fs.renameSync;
      fs.renameSync = (from,to) => { if(String(to).endsWith('pending-devices.json')) throw Error('injected failure'); return rename(from,to); };
      syncBuiltinESMExports();`);
    const r = f.run(['--import', preload, join(root, 'scripts/device.js'), 'approve', a]);
    assert.equal(r.status, 0, r.stderr);
    assert.equal(f.get('trusted')[0].deviceToken, a);
    assert.equal(f.get('pending')[0].deviceToken, a);
  } finally { f.close(); }
});

async function until(predicate, ms=3000) {
  const end = Date.now()+ms;
  while (Date.now()<end) {
    if (predicate()) return;
    await new Promise(r=>setTimeout(r,20));
  }
  throw Error('condition timeout');
}

test('real CLI watcher: approve unlocks, pending deny has no denied event, remote revoke invalidates socket and session', { timeout: 12000 }, async () => {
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
      CODEX_SERVER_NO_START:'1', CODEX_DATA_DIR:f.data, CODEX_BIN:mock,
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
    const first = await connect(a);
    assert.equal(f.cli('approve',a).status,0);
    await until(()=>first.events.some(e=>e.type==='device_status'&&e.payload.status==='approved'));
    assert.equal(f.get('trusted')[0].deviceToken,a);
    const second = await connect(b);
    assert.equal(f.cli('deny',b).status,0);
    await until(()=>f.get('pending').length===0);
    await new Promise(r=>setTimeout(r,500));
    assert.equal(second.sock.connected,true);
    assert.ok(!second.events.some(e=>e.type==='device_status'&&e.payload.status==='denied'));
    assert.equal(f.cli('deny',a).status,0);
    await until(()=>!first.sock.connected);
    assert.deepEqual(f.get('trusted'),[]);
    assert.ok(first.events.some(e=>e.type==='device_status'&&e.payload.status==='denied'));
    const replay=io(url,first.opts); sockets.push(replay);
    let result; replay.once('connect',()=>result='connected'); replay.once('connect_error',()=>result='rejected');
    await until(()=>result!==undefined);
    assert.equal(result,'rejected');
    assert.equal(second.sock.connected,true);
  } finally {
    sockets.forEach(sock=>sock.disconnect());
    if(server) await new Promise(resolve=>server.stopServer(resolve));
    f.close();
  }
});
