// Narrow read-only bridge. All paths/arguments come from the local trusted helper.
// Do not import server.js (would start the agent) or parse CLI stdout.
import { createHash, createHmac } from 'node:crypto';
import { constants, openSync, closeSync, fstatSync, readFileSync, readSync, realpathSync } from 'node:fs';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';

const PINNED = {
  'src/auth/devices.js': '6f6b0b218fc61a7be6ad681c781930766a960c7924839ddfcb0cb730c95ae2fd',
  'src/shared/data-dir.js': 'cf1571b7b3ed846f0afe238e219fd76e9d98a9de597c7726dea26c59f45c1d7f',
  'src/files/file-security.js': '10230e5efd2c036f425a1ea3bed31279500b9be0b56b74db4c198067a5696e8e',
};
const MAX = 1024 * 1024;
const TOKEN = /^[A-Za-z0-9._:-]{16,128}$/;
const root = process.argv[2];
const data = process.env.CODEX_DATA_DIR;
const key = readFileSync(0, 'utf8');
const mac = (label, value) => createHmac('sha256', Buffer.from(key, 'hex'))
  .update(label).update('\0').update(value).digest('hex');

function readBounded(path) {
  const fd = openSync(path, constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK);
  try {
    const before = fstatSync(fd);
    if (!before.isFile() || before.uid !== process.getuid() ||
        (before.mode & 0o077) || before.size > MAX) throw Error('unsafe state');
    const bytes = Buffer.alloc(MAX + 1);
    let n = 0;
    while (n < bytes.length) {
      const read = readSync(fd, bytes, n, bytes.length - n, null);
      if (!read) break;
      n += read;
    }
    const after = fstatSync(fd);
    if (n > MAX || n !== before.size || before.size !== after.size ||
        before.mtimeMs !== after.mtimeMs || before.ctimeMs !== after.ctimeMs) throw Error('changed state');
    return bytes.subarray(0, n);
  } finally { closeSync(fd); }
}
function snapshot() {
  const buffers = ['pending-devices.json', 'trusted-devices.json'].map(name => readBounded(join(data, name)));
  const tables = buffers.map((bytes, index) => {
    const rows = JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(bytes));
    if (!Array.isArray(rows) || rows.length > 256) throw Error('invalid state');
    const records = rows.map(row => index === 1 && typeof row === 'string'
      ? { deviceToken: row } : row);
    if (records.some(r => !r || typeof r !== 'object' || !TOKEN.test(r.deviceToken) ||
        typeof r.deviceToken !== 'string')) throw Error('invalid identity');
    if (new Set(records.map(r => r.deviceToken)).size !== records.length) throw Error('duplicate identity');
    return records;
  });
  const p = new Set(tables[0].map(r => r.deviceToken));
  if (tables[1].some(r => p.has(r.deviceToken))) throw Error('ambiguous state');
  return { buffers, tables };
}
const stamp = value => Number.isSafeInteger(value) && value > 0 ? value : null;
function kind(ua) {
  if (typeof ua !== 'string') return 'unknown';
  if (/Android/i.test(ua)) return 'android';
  if (/iPhone|iPad/i.test(ua)) return 'ios';
  if (/Windows/i.test(ua)) return 'windows';
  if (/Macintosh/i.test(ua)) return 'mac';
  if (/Linux/i.test(ua)) return 'linux';
  return 'unknown';
}
function browserType(ua) {
  if (typeof ua !== 'string') return 'unknown';
  if (/Edg(?:e|A|iOS)?\//i.test(ua)) return 'edge';
  if (/OPR\/|Opera\//i.test(ua)) return 'opera';
  if (/SamsungBrowser\//i.test(ua)) return 'samsung';
  if (/Firefox\/|FxiOS\//i.test(ua)) return 'firefox';
  if (/; wv\)|Version\/4\.0.*Chrome\//i.test(ua)) return 'unknown';
  if (/Chrome\/|CriOS\//i.test(ua)) return 'chrome';
  if (/Version\/[\d.]+.*Safari\//i.test(ua)) return 'safari';
  return 'unknown';
}
function project(row, pending) {
  return { ref: mac('device', row.deviceToken), deviceType: kind(row.userAgent), browserType: browserType(row.userAgent),
    requestedAt: pending ? stamp(row.ts) : null,
    approvedAt: pending ? null : stamp(row.approvedAt),
    lastSeenAt: pending ? null : stamp(row.lastSeenAt) ?? stamp(row.approvedAt) };
}
try {
  if (!/^[0-9a-f]{64}$/.test(key) || !root || !data ||
      realpathSync(root) !== root || realpathSync(data) !== data) throw Error('configuration');
  for (const [path, expected] of Object.entries(PINNED)) {
    const absolute = join(root, path);
    if (realpathSync(absolute) !== absolute ||
        createHash('sha256').update(readFileSync(absolute)).digest('hex') !== expected) {
      process.stdout.write(JSON.stringify({ error: 'upstream_version_mismatch' }));
      process.exit(0);
    }
  }
  // Strict independent read before/after: upstream getters intentionally map
  // some errors to empty arrays; never trust that fallback as a real empty list.
  const before = snapshot();
  const api = await import(pathToFileURL(join(root, 'src/auth/devices.js')).href);
  const rows = [api.getPendingDevices(), api.getTrustedDevices()];
  const after = snapshot();
  for (let i = 0; i < 2; i++) {
    if (!before.buffers[i].equals(after.buffers[i])) throw Error('changed snapshot');
    const expected = new Map(before.tables[i].map(r => [r.deviceToken, project(r, i === 0)]));
    if (rows[i].length !== expected.size || rows[i].some(r =>
        JSON.stringify(project(r, i === 0)) !== JSON.stringify(expected.get(r.deviceToken)))) throw Error('read mismatch');
  }
  const revision = mac('snapshot', JSON.stringify(before.buffers.map(b => b.toString('base64'))));
  process.stdout.write(JSON.stringify({
    revision, pending: rows[0].map(r => project(r, true)),
    authorized: rows[1].map(r => project(r, false)),
  }));
} catch {
  // Neither exceptions nor CLI output can contain user-provided data in IPC.
  process.stdout.write(JSON.stringify({ error: 'state_unavailable' }));
}
