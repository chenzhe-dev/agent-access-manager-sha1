"""Codex Mobile service adapter: pinned legacy queries and opt-in patched IPC."""
import hashlib
import json
import os
from pathlib import Path
import pwd
import re
import secrets
import socket
import socketserver
import struct
import stat
import subprocess
import time
import production_gate

LOADED_GATE_CODE_SHA256 = production_gate.digest(Path(__file__).read_bytes())

HERE = Path(__file__).resolve().parent
NODE = '/vol1/@appcenter/nodejs_v24/bin/node'
ROOT = '/home/nas-codex/codex-mobile'
DATA = ROOT + '/data'
KEY = secrets.token_hex(32)
MAX_REQUEST = 4096
MAX_RESPONSE = 256 * 1024
HEX = re.compile(r'[0-9a-f]{64}\Z')
ACTIONS = {'approve', 'deny', 'revoke'}
CAPABILITIES = {'list': True, 'approve': False, 'deny': False, 'revoke': False}


def unique(pairs):
    obj = {}
    for k, v in pairs:
        if k in obj:
            raise ValueError('duplicate key')
        obj[k] = v
    return obj


def decode(data):
    return json.loads(data, object_pairs_hook=unique)


def error(code, outcome='failed'):
    return {'ok': False, 'error': code, 'outcome': outcome,
            'persistence': 'not_attempted', 'runtime': 'not_attempted'}


def valid_hex(value):
    return isinstance(value, str) and HEX.fullmatch(value) is not None


def query():
    try:
        result = subprocess.run(
            [NODE, str(HERE / 'device-query.mjs'), ROOT],
            cwd=ROOT, env={'PATH': '/usr/bin:/bin', 'CODEX_DATA_DIR': DATA},
            input=KEY.encode(), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            timeout=3, check=True,
        )
        if len(result.stdout) > MAX_RESPONSE:
            return error('state_unavailable')
        body = decode(result.stdout)
        if body == {'error': 'upstream_version_mismatch'}:
            return error('upstream_version_mismatch')
        if not isinstance(body, dict) or set(body) != {'revision', 'pending', 'authorized'} or not valid_hex(body['revision']):
            return error('state_unavailable')
        if not valid_rows(body):
            return error('state_unavailable')
        return {'ok': True, **body, 'source': 'persisted', 'runtime': 'unconfirmed',
                'observedAt': int(time.time() * 1000), 'capabilities': CAPABILITIES, 'mode': 'legacy'}
    except subprocess.TimeoutExpired:
        return error('timeout')
    except (OSError, subprocess.SubprocessError, ValueError, TypeError, UnicodeError, RecursionError):
        return error('state_unavailable')


def valid_rows(body, live=False):
    seen = set()
    note_keys = set()
    for name in ('pending', 'authorized'):
        records = body[name]
        if not isinstance(records, list) or len(records) > 256:
            return False
        for record in records:
            base = {'ref', 'deviceType', 'requestedAt', 'approvedAt', 'lastSeenAt'}
            fields = base | {'browserType', 'noteKey'} if live else base | {'browserType'}
            if (not isinstance(record, dict) or (set(record) != fields and (live or set(record) != base))
                    or record.get('browserType', 'unknown') not in ('unknown','chrome','edge','safari','firefox','opera','samsung')
                    or (record.get('noteKey') is not None and (name == 'pending' or not valid_hex(record['noteKey'])))
                    or not valid_hex(record['ref']) or record['ref'] in seen
                    or record['deviceType'] not in ('unknown', 'android', 'ios', 'windows', 'mac', 'linux')
                    or any(v is not None and (type(v) is not int or not 0 < v <= 9007199254740991)
                           for v in (record['requestedAt'], record['approvedAt'], record['lastSeenAt']))):
                return False
            seen.add(record['ref'])
            key = record.get('noteKey')
            if key is not None:
                if key in note_keys:
                    return False
                note_keys.add(key)
    return True


PATCHED_FILES = {
    'public/index.html': '7e9c52357c61f4ad1313e350955a8bf4346709c845f96883e9dd5b287b473a7a',
    'server.js': 'ea76ddc8e035dab85465e41469c7a8d05aaf5076cfac1f745c4e230898ef8f22',
    'src/auth/devices.js': 'a1d363e5f43f1821861c4e3dfa78e47437dab80e236c28828821c473ed618f88',
    'src/auth/device-admin.js': '95ef233d035c9bce26b9f908ce751615311cc767888d77d76d1b1b64435e26e7',
    'src/ops/push-sender.js': '4d55cfcedc5e34161e92033b4a2f830fbcba26b707bfc2888c80f9325b9532a8',
    'scripts/device.js': '70f541a6da3d4be3316ce4d887e86fb8e0fd14050bb4725dbfe56e721f313170',
    'public/js/app.js': 'ea958b4de81c49e89281a12951140a65717787ac74b786d7d3d5a542cf2455dd',
    'public/js/util/device-session.js': '11fab4484a1a24fe7e8b4f3337d2d9fec18bd6aff5cb1934aac9904748278d9e',
    'src/files/file-security.js': '10230e5efd2c036f425a1ea3bed31279500b9be0b56b74db4c198067a5696e8e',
    'src/shared/data-dir.js': 'cf1571b7b3ed846f0afe238e219fd76e9d98a9de597c7726dea26c59f45c1d7f',
    'package-lock.json': 'b8f58c3818af28b7518b070f175b155e9ccc620a64e1654a6095a397376df736',
}

PROTOCOL = 'aam-device-admin/3'
LIVE_CAPABILITIES = dict.fromkeys(('list', 'approve', 'deny', 'revoke'), True)


def patched_mode():
    return os.environ.get('AAM_DEVICE_ADMIN_MODE') == 'patched' or os.environ.get('AAM_DEVICE_ADMIN_REVIEW_QUERY') == '1'


def write_gate(peer_pid=None, mutation=False):
    if os.environ.get('AAM_DEVICE_ADMIN_MODE') != 'patched':
        return False
    if production_gate.PROFILE == 'isolated-test':
        return os.environ.get('AAM_DEVICE_ADMIN_TEST_WRITES') == '1'
    if mutation and peer_pid is None:
        return False
    cfg = production_gate.authorization('helper', __file__, LOADED_GATE_CODE_SHA256, peer_pid=peer_pid)
    return production_gate.both_enabled(cfg)


def verify_patched():
    try:
        return all(hashlib.sha256((Path(ROOT) / name).read_bytes()).hexdigest() == digest
                   for name, digest in PATCHED_FILES.items())
    except OSError:
        return False


def uncertain(code):
    return {'ok': False, 'error': code, 'outcome': 'unknown', 'persistence': 'unknown',
            'runtime': 'unknown', 'push': 'unknown'}


def live_request(request, peer_pid=None):
    mutation = request['action'] != 'list'
    sent = False
    if not verify_patched():
        return error('upstream_version_mismatch')
    if mutation and production_gate.PROFILE == 'production' and not write_gate(peer_pid, mutation=True):
        return error('mutation_disabled','not_executed')
    try:
        path = DATA + '/device-admin.sock'
        parent = os.lstat(DATA)
        info = os.lstat(path)
        if (not stat.S_ISDIR(parent.st_mode) or parent.st_uid != os.getuid() or stat.S_IMODE(parent.st_mode) != 0o700
                or not stat.S_ISSOCK(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o600):
            return error('state_unavailable')
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
            conn.settimeout(3)
            conn.connect(path)
            _, uid, _ = struct.unpack('3i', conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
            if uid != os.getuid():
                return error('state_unavailable')
            if mutation and production_gate.PROFILE == 'production' and not write_gate(peer_pid, mutation=True):
                return error('mutation_disabled','not_executed')
            sent = True
            conn.sendall(json.dumps(request, separators=(',', ':')).encode() + b'\n')
            with conn.makefile('rb') as stream:
                data = stream.readline(MAX_RESPONSE + 1)
        if len(data) > MAX_RESPONSE or not data.endswith(b'\n'):
            raise ValueError('invalid response')
        body = decode(data)
        if not isinstance(body, dict) or type(body.get('ok')) is not bool:
            raise ValueError('invalid response')
        if not body['ok']:
            if (set(body) == {'ok', 'error', 'outcome', 'persistence', 'runtime', 'push'}
                    and body['error'] in ('invalid_request', 'state_conflict', 'state_unavailable')
                    and (body['outcome'], body['persistence'], body['runtime'], body['push']) ==
                        ('failed', 'not_attempted', 'not_attempted', 'not_attempted')):
                return body
            if (mutation and set(body) == {'ok', 'error', 'outcome', 'persistence', 'runtime', 'push'}
                    and body['error'] == 'operation_failed' and body['outcome'] == 'partial'
                    and body['persistence'] in ('confirmed', 'unknown')
                    and body['runtime'] in ('confirmed', 'unconfirmed', 'unknown')
                    and body['push'] in ('confirmed', 'pending', 'not_applicable', 'unknown')):
                return body
            raise ValueError('invalid error')
        if mutation:
            if (set(body) == {'ok', 'outcome', 'persistence', 'runtime', 'push'}
                    and (body['outcome'], body['persistence'], body['runtime']) == ('success', 'confirmed', 'confirmed')
                    and body['push'] == ('not_applicable' if request['action'] == 'approve' else 'confirmed')):
                return body
            raise ValueError('invalid result')
        if (set(body) != {'ok', 'revision', 'pending', 'authorized', 'source', 'runtime', 'observedAt', 'capabilities', 'protocol', 'push'}
                or body['protocol'] != PROTOCOL or not valid_hex(body['revision'])
                or body['source'] != 'persisted' or body['runtime'] != 'unconfirmed'
                or type(body['observedAt']) is not int or body['capabilities'] != LIVE_CAPABILITIES
                or any(type(v) is not bool for v in body['capabilities'].values())
                or body['push'] not in ('confirmed', 'pending') or not valid_rows(body, live=True)):
            raise ValueError('invalid listing')
        return {**{k: v for k, v in body.items() if k != 'protocol'}, 'mode': 'live',
                'capabilities': LIVE_CAPABILITIES if write_gate() else CAPABILITIES}
    except TimeoutError:
        return uncertain('timeout') if mutation and sent else error('timeout')
    except (OSError, ValueError, TypeError, UnicodeError, RecursionError):
        return uncertain('state_unavailable') if mutation and sent else error('state_unavailable')


def query_live():
    return live_request({'action': 'list'})


def current_query():
    return query_live() if patched_mode() else query()


def dispatch(request, peer_pid=None):
    if not isinstance(request, dict):
        return error('invalid_request')
    action = request.get('action')
    if action == 'list' and set(request) == {'action'}:
        return current_query()
    if (not isinstance(action, str) or action not in ACTIONS or set(request) != {'action', 'ref', 'revision'}
            or not valid_hex(request['ref']) or not valid_hex(request['revision'])):
        return error('invalid_request')
    result = current_query()
    if not result['ok']:
        return result
    targets = result['authorized' if action == 'revoke' else 'pending']
    if result['revision'] != request['revision'] or not any(row['ref'] == request['ref'] for row in targets):
        return error('state_conflict')
    if not patched_mode() or not write_gate(peer_pid, mutation=True) or result['capabilities'].get(action) is not True:
        return error('mutation_disabled', 'not_executed')
    # Upstream repeats the revision/state check in the only writer. Never retry.
    if production_gate.PROFILE == 'production':
        return live_request(request, peer_pid=peer_pid)
    return live_request(request)


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        self.request.settimeout(2)
        try:
            pid, uid, gid = struct.unpack('3i', self.request.getsockopt(
                socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize('3i')))
            if uid != pwd.getpwnam('codex-mobile-link').pw_uid:
                return
            line = self.rfile.readline(MAX_REQUEST + 1)
            if len(line) > MAX_REQUEST or not line.endswith(b'\n'):
                result = error('invalid_request')
            else:
                try:
                    result = dispatch(decode(line), peer_pid=pid)
                except (ValueError, TypeError, UnicodeError, RecursionError):
                    result = error('invalid_request')
            self.wfile.write(json.dumps(result, separators=(',', ':')).encode() + b'\n')
        except (OSError, KeyError):
            return


class LocalServer(socketserver.UnixStreamServer):
    def handle_error(self, request, client_address):
        # No raw request/response or traceback locals in the journal.
        pass


def main():
    # systemd socket activation; never bind a network socket.
    if os.environ.get('LISTEN_PID') != str(os.getpid()) or os.environ.get('LISTEN_FDS') != '1':
        raise RuntimeError('expected one systemd socket')
    with LocalServer('/unused', Handler, bind_and_activate=False) as server:
        server.socket.close()
        server.socket = socket.socket(fileno=3)
        if server.socket.family != socket.AF_UNIX or server.socket.getsockopt(socket.SOL_SOCKET, socket.SO_ACCEPTCONN) != 1:
            raise RuntimeError('invalid listener')
        server.serve_forever()


if __name__ == '__main__':
    main()
