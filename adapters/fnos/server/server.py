import http.client
import json
import os
import re
from pathlib import Path
import signal
import socket
import socketserver
import stat
import subprocess
import sys
from http.server import BaseHTTPRequestHandler
from urllib.parse import urlsplit

from linkprobe import PORT, public_addresses, websocket_ready

BASE = '/app/codex-mobile-link'
HERE = Path(__file__).resolve().parent
HTML = (HERE / 'index.html').read_bytes()
DEVICE_BASE = '/api/device-approval/v1'
DEVICE_SOCKET = '/run/codex-mobile-link-device.sock'
DEVICE_ACTIONS = ('approve', 'deny', 'revoke')
DEVICE_MAX_RESPONSE = 256 * 1024


def device_error(code, outcome='failed'):
    return {'ok': False, 'error': code, 'outcome': outcome,
            'persistence': 'not_attempted', 'runtime': 'not_attempted'}


def device_decode(data):
    def unique(pairs):
        result = {}
        for k, v in pairs:
            if k in result:
                raise ValueError('duplicate key')
            result[k] = v
        return result
    return json.loads(data, object_pairs_hook=unique)


def device_hex(value):
    return isinstance(value, str) and re.fullmatch('[0-9a-f]{64}', value) is not None


def device_request(request):
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
            conn.settimeout(5)
            conn.connect(DEVICE_SOCKET)
            conn.sendall(json.dumps(request, separators=(',', ':')).encode() + b'\n')
            with conn.makefile('rb') as stream:
                data = stream.readline(DEVICE_MAX_RESPONSE + 1)
        if len(data) > DEVICE_MAX_RESPONSE or not data.endswith(b'\n'):
            return device_error('helper_unavailable')
        result = device_decode(data)
        if not isinstance(result, dict) or type(result.get('ok')) is not bool:
            return device_error('helper_unavailable')
        if not result['ok']:
            code = result.get('error')
            if code not in ('invalid_request', 'state_conflict', 'mutation_disabled',
                            'state_unavailable', 'upstream_version_mismatch', 'timeout'):
                return device_error('helper_unavailable')
            return device_error(code, 'not_executed' if code == 'mutation_disabled' else 'failed')
        if request['action'] != 'list':
            # No modification is enabled in P2, even if a mismatched helper says otherwise.
            return device_error('helper_unavailable')
        expected = {'ok', 'revision', 'pending', 'authorized', 'source', 'runtime',
                    'observedAt', 'capabilities'}
        if (set(result) != expected or not device_hex(result['revision'])
                or result['source'] != 'persisted' or result['runtime'] != 'unconfirmed'
                or result['capabilities'] != {'list': True, 'approve': False, 'deny': False, 'revoke': False}
                or type(result['observedAt']) is not int):
            return device_error('helper_unavailable')
        seen = set()
        for state in ('pending', 'authorized'):
            rows = result[state]
            if not isinstance(rows, list) or len(rows) > 256:
                return device_error('helper_unavailable')
            for row in rows:
                if (not isinstance(row, dict) or set(row) != {'ref', 'deviceType', 'requestedAt', 'approvedAt', 'lastSeenAt'}
                        or not device_hex(row['ref']) or row['ref'] in seen
                        or row['deviceType'] not in ('unknown', 'android', 'ios', 'windows', 'mac', 'linux')
                        or any(row[k] is not None and (type(row[k]) is not int or not 0 < row[k] <= 9007199254740991)
                               for k in ('requestedAt', 'approvedAt', 'lastSeenAt'))):
                    return device_error('helper_unavailable')
                seen.add(row['ref'])
        return result
    except TimeoutError:
        return device_error('timeout')
    except (OSError, ValueError, TypeError, UnicodeError, RecursionError):
        return device_error('helper_unavailable')


def device_path(path):
    if path.startswith(BASE + '/'):
        path = path[len(BASE):]
    return path


def device_origin(headers):
    # Root-managed exact external HTTPS origin; never use request Host or
    # forwarded headers for authorization. Missing configuration fails closed.
    origin = os.environ.get('AAM_DEVICE_ADMIN_ORIGIN', '')
    try:
        url = urlsplit(origin)
        if (url.scheme != 'https' or not url.hostname or url.username is not None
                or url.password is not None or url.path or url.query or url.fragment
                or any(c.isspace() for c in origin) or url.port == 0):
            return False
    except ValueError:
        return False
    return (headers.get_all('Origin') == [origin]
            and headers.get_all('Sec-Fetch-Site') == ['same-origin']
            and headers.get_all('X-AAM-Device-Action') == ['1'])



def current_link():
    try:
        addresses = public_addresses()
    except (ValueError, OSError, subprocess.SubprocessError):
        return {'error': '无法读取 NAS 的公网 IPv6，请稍后刷新。'}
    if not addresses:
        return {'error': 'NAS 目前没有可用的公网 IPv6。'}
    for address in addresses:
        origin = f'https://[{address}]:{PORT}'
        try:
            if websocket_ready(address, origin):
                return {'url': f'{origin}/'}
        except (OSError, http.client.HTTPException):
            continue
    return {'repairable': True, 'error': 'Codex Chat 的 HTTPS 或 WebSocket 尚未就绪。'}


class Handler(BaseHTTPRequestHandler):
    def is_admin(self):
        return (
            self.headers.get_all('X-Trim-Userid') == [os.environ.get('AAM_ADMIN_UID', '1000')]
            and self.headers.get_all('X-Trim-Isadmin') == ['true']
        )

    def do_GET(self):
        if not self.is_admin():
            self.respond(403, b'')
        elif device_path(self.path) in (DEVICE_BASE + '/devices', DEVICE_BASE + '/capabilities'):
            result = device_request({'action': 'list'})
            if result['ok'] and device_path(self.path).endswith('/capabilities'):
                result = {'ok': True, 'capabilities': result['capabilities'], 'runtime': 'unconfirmed'}
            self.device_respond(result)
        elif self.path in (BASE, BASE + '/', '/'):
            self.respond(200, HTML, 'text/html; charset=utf-8')
        elif self.path in (BASE + '/current', '/current'):
            result = current_link()
            self.respond(200 if 'url' in result else 503, json.dumps(result).encode(), 'application/json')
        else:
            self.respond(404, b'')

    def device_respond(self, result):
        status = 200 if result['ok'] else {
            'invalid_request': 400, 'state_conflict': 409, 'timeout': 504,
        }.get(result['error'], 503)
        self.respond(status, json.dumps(result, separators=(',', ':')).encode(), 'application/json')

    def device_post(self, action):
        self.close_connection = True
        if not self.is_admin() or not device_origin(self.headers):
            return self.respond(403, b'')
        lengths = self.headers.get_all('Content-Length')
        if self.headers.get_all('Transfer-Encoding') is not None or not lengths or len(lengths) != 1:
            return self.device_respond(device_error('invalid_request'))
        if self.headers.get_all('Content-Type') != ['application/json']:
            return self.respond(415, b'')
        if not re.fullmatch('[0-9]{1,5}', lengths[0]):
            return self.device_respond(device_error('invalid_request'))
        size = int(lengths[0])
        if not 0 < size <= 1024:
            return self.respond(413, b'')
        try:
            self.connection.settimeout(2)
            raw = self.rfile.read(size)
            if len(raw) != size:
                raise ValueError('short body')
            payload = device_decode(raw)
            if (not isinstance(payload, dict) or set(payload) != {'ref', 'revision'}
                    or not device_hex(payload['ref']) or not device_hex(payload['revision'])):
                raise ValueError('invalid fields')
        except (OSError, ValueError, TypeError, UnicodeError, RecursionError):
            return self.device_respond(device_error('invalid_request'))
        self.device_respond(device_request({'action': action, **payload}))

    def do_POST(self):
        path = device_path(self.path)
        if path in tuple(DEVICE_BASE + '/' + action for action in DEVICE_ACTIONS):
            return self.device_post(path.rsplit('/', 1)[1])
        if (not self.is_admin() or self.headers.get_all('X-Codex-Link-Repair') != ['1']
                or self.headers.get('Sec-Fetch-Site') not in (None, 'same-origin')):
            self.respond(403, b'')
        elif self.path in (BASE + '/copy-token', '/copy-token'):
            connection = http.client.HTTPConnection('localhost', timeout=3)
            try:
                connection.sock = socket.socket(socket.AF_UNIX)
                connection.sock.settimeout(3)
                connection.sock.connect('/run/codex-mobile-link-token.sock')
                connection.request('POST', '/copy', headers={
                    'X-Trim-Userid': os.environ.get('AAM_ADMIN_UID', '1000'), 'X-Trim-Isadmin': 'true',
                    'X-Codex-Mobile-Link-Token': '1', 'Sec-Fetch-Site': 'same-origin'})
                response = connection.getresponse()
                body = response.read(8193)
                if response.status != 200 or len(body) > 8192:
                    self.respond(503, b'')
                else:
                    self.respond(200, body, 'text/plain; charset=utf-8')
            except (OSError, http.client.HTTPException):
                self.respond(503, b'')
            finally:
                connection.close()
        elif self.path not in (BASE + '/repair', '/repair'):
            self.respond(404, b'')
        else:
            try:
                with socket.socket(socket.AF_UNIX) as trigger:
                    trigger.settimeout(2)
                    trigger.connect('/run/codex-mobile-link-repair.sock')
            except OSError:
                self.respond(503, b'')
            else:
                self.respond(202, b'')

    def respond(self, status, body, mime='text/plain'):
        self.send_response(status)
        self.send_header('Content-Type', mime)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Security-Policy',
                         "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                         "connect-src 'self'; frame-ancestors 'self'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        pass


def main():
    path = Path(sys.argv[1])
    if path.exists() or path.is_symlink():
        if not stat.S_ISSOCK(path.lstat().st_mode):
            raise RuntimeError('Gateway socket path is already occupied')
        path.unlink()

    def stop(signum, frame):
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, stop)
    os.umask(0o177)
    with socketserver.UnixStreamServer(str(path), Handler) as server:
        try:
            server.serve_forever()
        finally:
            path.unlink(missing_ok=True)


if __name__ == '__main__':
    main()
