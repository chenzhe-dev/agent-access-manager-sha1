import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync,realpathSync} from 'node:fs';
import {join} from 'node:path';
test('waiting page no longer advertises unsafe TTY approval',()=>{
 const root=realpathSync(process.env.AAM_TEST_UPSTREAM_ROOT||'/nonexistent');
 assert.ok(!root.startsWith('/home/nas-codex')&&!root.startsWith('/vol1/'));
 const html=readFileSync(join(root,'public/index.html'),'utf8');
 const waiting=html.match(/<div id="device-auth">([\s\S]*?)<\/div>/)[1];
 assert.doesNotMatch(waiting,/回车/);assert.match(waiting,/管理界面/);
 assert.match(html,/node scripts\/device.js approve/);
 const server=readFileSync(join(root,'server.js'),'utf8');
 assert.match(server,/process.stdin.isTTY && process.env.CODEX_DEVICE_ADMIN !== '1'/);
});
