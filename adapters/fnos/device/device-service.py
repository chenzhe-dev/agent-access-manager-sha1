"""Read-only Codex Mobile adapter; P2.1 live query transport is review-only."""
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
                'observedAt': int(time.time() * 1000), 'capabilities': CAPABILITIES}
    except subprocess.TimeoutExpired:
        return error('timeout')
    except (OSError, subprocess.SubprocessError, ValueError, TypeError, UnicodeError, RecursionError):
        return error('state_unavailable')


def valid_rows(body):
    seen = set()
    for name in ('pending', 'authorized'):
        records = body[name]
        if not isinstance(records, list) or len(records) > 256:
            return False
        for record in records:
            if (not isinstance(record, dict) or set(record) != {'ref', 'deviceType', 'requestedAt', 'approvedAt', 'lastSeenAt'}
                    or not valid_hex(record['ref']) or record['ref'] in seen
                    or record['deviceType'] not in ('unknown', 'android', 'ios', 'windows', 'mac', 'linux')
                    or any(v is not None and (type(v) is not int or not 0 < v <= 9007199254740991)
                           for v in (record['requestedAt'], record['approvedAt'], record['lastSeenAt']))):
                return False
            seen.add(record['ref'])
    return True


def query_live():
    # Review-only transport. No write request is forwarded until live tests pass.
    try:
        path = DATA + '/device-admin.sock'
        info = os.lstat(path)
        if not stat.S_ISSOCK(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o600:
            return error('state_unavailable')
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
            conn.settimeout(3)
            conn.connect(path)
            _, uid, _ = struct.unpack('3i', conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
            if uid != os.getuid():
                return error('state_unavailable')
            conn.sendall(b'{"action":"list"}\n')
            with conn.makefile('rb') as stream:
                data = stream.readline(MAX_RESPONSE + 1)
        if len(data) > MAX_RESPONSE or not data.endswith(b'\n'):
            return error('state_unavailable')
        body = decode(data)
        if (not isinstance(body, dict) or set(body) != {'ok', 'revision', 'pending', 'authorized', 'source', 'runtime', 'observedAt', 'capabilities'}
                or body['ok'] is not True or not valid_hex(body['revision']) or body['source'] != 'persisted'
                or body['runtime'] != 'unconfirmed' or type(body['observedAt']) is not int
                or body['capabilities'] != dict.fromkeys(('list', 'approve', 'deny', 'revoke'), True)
                or not valid_rows(body)):
            return error('state_unavailable')
        return {**body, 'capabilities': CAPABILITIES}
    except TimeoutError:
        return error('timeout')
    except (OSError, ValueError, TypeError, UnicodeError, RecursionError):
        return error('state_unavailable')


def current_query():
    return query_live() if os.environ.get('AAM_DEVICE_ADMIN_REVIEW_QUERY') == '1' else query()


def dispatch(request):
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
    # Neither the P2 snapshot nor the candidate live transport is cleared
    # for writes. Do not forward mutations until real IPC tests pass.
    return error('mutation_disabled', 'not_executed')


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
                    result = dispatch(decode(line))
                except (ValueError, TypeError, UnicodeError, RecursionError):
                    result = error('invalid_request')
            self.wfile.write(json.dumps(result, separators=(',', ':')).encode() + b'\n')
        except (OSError, KeyError):
            return


def main():
    # systemd socket activation; never bind a network socket.
    if os.environ.get('LISTEN_PID') != str(os.getpid()) or os.environ.get('LISTEN_FDS') != '1':
        raise RuntimeError('expected one systemd socket')
    with socketserver.UnixStreamServer('/unused', Handler, bind_and_activate=False) as server:
        server.socket.close()
        server.socket = socket.socket(fileno=3)
        if server.socket.family != socket.AF_UNIX or server.socket.getsockopt(socket.SOL_SOCKET, socket.SO_ACCEPTCONN) != 1:
            raise RuntimeError('invalid listener')
        server.serve_forever()


if __name__ == '__main__':
    main()
