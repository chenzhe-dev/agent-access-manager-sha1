"""Read-only Codex Mobile adapter; mutations deliberately disabled (see P2 design)."""
import json
import os
from pathlib import Path
import pwd
import re
import secrets
import socket
import socketserver
import struct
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
        seen = set()
        for name in ('pending', 'authorized'):
            records = body[name]
            if not isinstance(records, list) or len(records) > 256:
                return error('state_unavailable')
            for record in records:
                if (not isinstance(record, dict) or set(record) != {'ref', 'deviceType', 'requestedAt', 'approvedAt', 'lastSeenAt'}
                        or not valid_hex(record['ref']) or record['ref'] in seen
                        or record['deviceType'] not in ('unknown', 'android', 'ios', 'windows', 'mac', 'linux')
                        or any(v is not None and (type(v) is not int or not 0 < v <= 9007199254740991)
                               for v in (record['requestedAt'], record['approvedAt'], record['lastSeenAt']))):
                    return error('state_unavailable')
                seen.add(record['ref'])
        return {'ok': True, **body, 'source': 'persisted', 'runtime': 'unconfirmed',
                'observedAt': int(time.time() * 1000), 'capabilities': CAPABILITIES}
    except subprocess.TimeoutExpired:
        return error('timeout')
    except (OSError, subprocess.SubprocessError, ValueError, TypeError, UnicodeError, RecursionError):
        return error('state_unavailable')


def dispatch(request):
    if not isinstance(request, dict):
        return error('invalid_request')
    action = request.get('action')
    if action == 'list' and set(request) == {'action'}:
        return query()
    if (not isinstance(action, str) or action not in ACTIONS or set(request) != {'action', 'ref', 'revision'}
            or not valid_hex(request['ref']) or not valid_hex(request['revision'])):
        return error('invalid_request')
    result = query()
    if not result['ok']:
        return result
    targets = result['authorized' if action == 'revoke' else 'pending']
    if result['revision'] != request['revision'] or not any(row['ref'] == request['ref'] for row in targets):
        return error('state_conflict')
    # No override flag: even immediately after this check another writer
    # can replace either file. Do not invoke upstream mutation from IPC.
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
