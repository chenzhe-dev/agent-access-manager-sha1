import errno
import http.client
import json
import os
import re
from pathlib import Path
import signal
import socket
import socketserver
import stat
import sys
from http.server import BaseHTTPRequestHandler
from urllib.parse import urlsplit

from network_monitor import NetworkMonitor, public_snapshot
from agent_network import diagnose, service_config
from certificate_service import CertificateMonitor, summary as certificate_summary, ERRORS
from certificate_info import inspect as inspect_certificate, MAX_CERT, pem, san_matches
from public_ca import reviewed_root
import production_gate
import device_notes

LOADED_GATE_CODE_SHA256 = production_gate.digest(Path(__file__).read_bytes())

BASE = '/app/codex-mobile-link'
HERE = Path(__file__).resolve().parent
HTML = (HERE / 'index.html').read_bytes()
DEVICE_ASSETS = {
    '/device-ui/' + name: (HERE / 'device-ui' / name).read_bytes()
    for name in ('api.mjs', 'model.mjs', 'view.mjs', 'controller.mjs')
}
DASHBOARD_ASSETS = {
    '/dashboard-ui/' + name: ((HERE / 'dashboard-ui' / name).read_bytes(),
        'text/css; charset=utf-8' if name.endswith('.css') else 'text/javascript; charset=utf-8')
    for name in ('api.mjs', 'access-model.mjs', 'navigation.mjs', 'controller.mjs', 'style.css')
}
DASHBOARD_ASSETS['/dashboard-ui/logo.png'] = ((HERE.parent / 'ui/images/icon_64.png').read_bytes(), 'image/png')
DEVICE_BASE = '/api/device-approval/v1'
DEVICE_SOCKET = '/run/codex-mobile-link-device.sock'
DEVICE_ACTIONS = ('approve', 'deny', 'revoke')
DEVICE_MAX_RESPONSE = 256 * 1024
NETWORK_BASE = '/api/network/v1'
NETWORK = NetworkMonitor()
CERTIFICATE_BASE = '/api/certificates/v1'
CERTIFICATES = CertificateMonitor(NETWORK.snapshot, lambda:service_config()['port'])
CERTIFICATE_ASSETS = {
    '/certificate-ui/' + name: (HERE / 'certificate-ui' / name).read_bytes()
    for name in ('api.mjs','view.mjs','alerts.mjs','controller.mjs')
}
NETWORK_ASSETS = {
    '/network-ui/' + name: (HERE / 'network-ui' / name).read_bytes()
    for name in ('api.mjs', 'model.mjs', 'view.mjs')
}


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


def production_http_config():
    return production_gate.authorization('http', __file__, LOADED_GATE_CODE_SHA256)


def http_write_gate(origin=None, mutation=False):
    if production_gate.PROFILE == 'isolated-test':
        return os.environ.get('AAM_DEVICE_ADMIN_TEST_WRITES') == '1'
    cfg = production_http_config()
    return (production_gate.both_enabled(cfg)
            and (not mutation or origin == cfg['origin'])
            and production_gate.tls_valid(cfg))


def device_request(request, origin=None):
    mutation = request['action'] != 'list'
    sent = False
    cfg_at_send = None
    if mutation:
        if production_gate.PROFILE == 'production':
            cfg_at_send = production_http_config()
            if (not production_gate.both_enabled(cfg_at_send) or origin != cfg_at_send['origin']
                    or not production_gate.tls_valid(cfg_at_send)):
                return device_error('mutation_disabled', 'not_executed')
        elif not http_write_gate(origin, mutation=True):
            return device_error('mutation_disabled', 'not_executed')
    def unavailable(code='helper_unavailable'):
        if mutation and sent:
            return {'ok': False, 'error': code, 'outcome': 'unknown', 'persistence': 'unknown',
                    'runtime': 'unknown', 'push': 'unknown'}
        return device_error(code)
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
            conn.settimeout(5)
            conn.connect(DEVICE_SOCKET)
            if mutation and production_gate.PROFILE == 'production':
                cfg = production_http_config()
                if cfg != cfg_at_send:
                    return device_error('mutation_disabled','not_executed')
            sent = True
            conn.sendall(json.dumps(request, separators=(',', ':')).encode() + b'\n')
            with conn.makefile('rb') as stream:
                data = stream.readline(DEVICE_MAX_RESPONSE + 1)
        if len(data) > DEVICE_MAX_RESPONSE or not data.endswith(b'\n'):
            return unavailable()
        result = device_decode(data)
        if not isinstance(result, dict) or type(result.get('ok')) is not bool:
            return unavailable()
        if not result['ok']:
            code = result.get('error')
            if code not in ('invalid_request', 'state_conflict', 'mutation_disabled', 'state_unavailable',
                            'upstream_version_mismatch', 'timeout', 'operation_failed', 'helper_unavailable'):
                return unavailable()
            if (set(result) == {'ok', 'error', 'outcome', 'persistence', 'runtime', 'push'}
                    and mutation and result['outcome'] in ('partial', 'unknown')
                    and result['persistence'] in ('confirmed', 'unknown')
                    and result['runtime'] in ('confirmed', 'unconfirmed', 'unknown')
                    and result['push'] in ('confirmed', 'pending', 'not_applicable', 'unknown')):
                return result
            if (set(result) in ({'ok', 'error', 'outcome', 'persistence', 'runtime'}, {'ok', 'error', 'outcome', 'persistence', 'runtime', 'push'})
                    and result['outcome'] in ('failed', 'not_executed') and result['persistence'] == result['runtime'] == 'not_attempted'
                    and result.get('push', 'not_attempted') == 'not_attempted'):
                return result
            return unavailable()
        if mutation:
            if (set(result) == {'ok', 'outcome', 'persistence', 'runtime', 'push'}
                    and (result['outcome'], result['persistence'], result['runtime']) == ('success', 'confirmed', 'confirmed')
                    and result['push'] == ('not_applicable' if request['action'] == 'approve' else 'confirmed')):
                return result
            return unavailable()
        expected = {'ok', 'revision', 'pending', 'authorized', 'source', 'runtime', 'observedAt', 'capabilities'}
        live = set(result) == expected | {'mode', 'push'} and result.get('mode') == 'live'
        caps = result.get('capabilities')
        readonly = {'list': True, 'approve': False, 'deny': False, 'revoke': False}
        writable = dict.fromkeys(readonly, True)
        if (set(result) not in (expected, expected | {'mode'}, expected | {'mode', 'push'}) or not device_hex(result['revision'])
                or result['source'] != 'persisted' or result['runtime'] != 'unconfirmed'
                or caps not in (readonly, writable) or any(type(v) is not bool for v in caps.values())
                or (caps == writable and not live)
                or ('mode' in result and not live and (result['mode'] != 'legacy' or 'push' in result))
                or (live and result['push'] not in ('confirmed', 'pending'))
                or type(result['observedAt']) is not int):
            return unavailable()
        if caps == writable and not http_write_gate():
            result['capabilities'] = readonly
        seen = set()
        note_keys = set()
        for state in ('pending', 'authorized'):
            rows = result[state]
            if not isinstance(rows, list) or len(rows) > 256:
                return unavailable()
            for row in rows:
                base = {'ref', 'deviceType', 'requestedAt', 'approvedAt', 'lastSeenAt'}
                fields = base | {'browserType', 'noteKey'} if live else base | {'browserType'}
                if (not isinstance(row, dict) or (set(row) != fields and (live or set(row) != base))
                        or row.get('browserType', 'unknown') not in ('unknown','chrome','edge','safari','firefox','opera','samsung')
                        or (row.get('noteKey') is not None and (state == 'pending' or not device_hex(row['noteKey'])))
                        or not device_hex(row['ref']) or row['ref'] in seen
                        or row['deviceType'] not in ('unknown', 'android', 'ios', 'windows', 'mac', 'linux')
                        or any(row[k] is not None and (type(row[k]) is not int or not 0 < row[k] <= 9007199254740991)
                               for k in ('requestedAt', 'approvedAt', 'lastSeenAt'))):
                    return unavailable()
                seen.add(row['ref'])
                key = row.get('noteKey')
                if key is not None:
                    if key in note_keys:
                        return unavailable()
                    note_keys.add(key)
        return result
    except TimeoutError:
        return unavailable('timeout')
    except (OSError, ValueError, TypeError, UnicodeError, RecursionError):
        return unavailable()


def device_path(path):
    if path.startswith(BASE + '/'):
        path = path[len(BASE):]
    return path


def device_origin(headers):
    # Root-managed exact external HTTPS origin; never use request Host or
    # forwarded headers for authorization. Missing configuration fails closed.
    if production_gate.PROFILE == 'isolated-test':
        origin = os.environ.get('AAM_DEVICE_ADMIN_ORIGIN', '')
    else:
        cfg = production_http_config()
        if cfg is None:
            return False
        origin = cfg['origin']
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



def network_diagnostic(reveal=False):
    return diagnose(NETWORK.refresh(), reveal=reveal)


def current_link():
    report = network_diagnostic(reveal=True)
    # Retain the original successful URL/error response contract for callers.
    if 'url' in report:
        return {'url': report['url'], 'diagnostic': {k:v for k,v in report.items() if k!='url'}}
    error = ('NAS 目前没有有效的稳定公网 IPv6 候选。' if report['address']['reason']=='no_candidate'
             else '无法读取指定网络接口或接口不可用。' if report['address']['status'] != 'normal'
             else 'Agent 服务端口未配置或无效。' if report['service']['port'] is None
             else 'Codex Chat 的 HTTPS 或 WebSocket 尚未就绪。')
    return {'error': error, 'repairable': report['repairable'], 'diagnostic': report}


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
            if device_path(self.path).endswith('/capabilities'):
                if result['ok']:
                    result = {'ok': True, 'capabilities': result['capabilities'], 'runtime': 'unconfirmed', **{k: result[k] for k in ('mode', 'push') if k in result}}
                authorization = production_gate.authorization_status(result.get('ok') is True and
                    all(result['capabilities'].get(k) is True for k in DEVICE_ACTIONS))
                if authorization is not None:
                    result['authorization'] = authorization
            elif result['ok']:
                result = device_notes.enrich(result)
            self.device_respond(result)
        elif device_path(self.path) == NETWORK_BASE + '/status':
            result = {**public_snapshot(NETWORK.snapshot()), 'service': service_config()}
            self.respond(200, json.dumps(result).encode(), 'application/json')
        elif device_path(self.path) == NETWORK_BASE + '/addresses':
            if (self.headers.get_all('X-AAM-Network-View') != ['1']
                    or self.headers.get_all('Sec-Fetch-Site') not in (None, ['same-origin'])):
                return self.respond(403, b'')
            result = {**public_snapshot(NETWORK.refresh(), reveal=True), 'service': service_config()}
            self.respond(200, json.dumps(result).encode(), 'application/json')
        elif device_path(self.path) == NETWORK_BASE + '/diagnostic':
            self.respond(200, json.dumps(network_diagnostic()).encode(), 'application/json')
        elif device_path(self.path) == CERTIFICATE_BASE + '/status':
            report,checking=CERTIFICATES.snapshot()
            self.respond(200,json.dumps({'checking':checking,'report':certificate_summary(report)}).encode(),'application/json')
        elif device_path(self.path) in (CERTIFICATE_BASE+'/details',CERTIFICATE_BASE+'/root.cer',CERTIFICATE_BASE+'/root.pem'):
            if not self.certificate_action():
                return self.respond(403,b'')
            if device_path(self.path).endswith('/details'):
                report,checking=CERTIFICATES.snapshot()
                return self.respond(200,json.dumps({'checking':checking,'report':report}).encode(),'application/json')
            der,_=reviewed_root()
            if der is None:
                return self.respond(404,b'')
            is_pem=device_path(self.path).endswith('.pem')
            return self.respond(200,pem(der) if is_pem else der,
                                'application/x-pem-file' if is_pem else 'application/pkix-cert')
        elif device_path(self.path) in CERTIFICATE_ASSETS:
            self.respond(200,CERTIFICATE_ASSETS[device_path(self.path)],'text/javascript; charset=utf-8')
        elif device_path(self.path) in NETWORK_ASSETS:
            self.respond(200, NETWORK_ASSETS[device_path(self.path)], 'text/javascript; charset=utf-8')
        elif device_path(self.path) in DEVICE_ASSETS:
            self.respond(200, DEVICE_ASSETS[device_path(self.path)], 'text/javascript; charset=utf-8')
        elif device_path(self.path) in DASHBOARD_ASSETS:
            body, mime = DASHBOARD_ASSETS[device_path(self.path)]
            self.respond(200, body, mime)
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
            expected = {'ref', 'revision', 'note'} if action == 'note' else {'ref', 'revision'}
            if (not isinstance(payload, dict) or set(payload) != expected
                    or (action == 'note' and not device_notes.valid_note(payload['note']))
                    or not device_hex(payload['ref']) or not device_hex(payload['revision'])):
                raise ValueError('invalid fields')
        except (OSError, ValueError, TypeError, UnicodeError, RecursionError):
            return self.device_respond(device_error('invalid_request'))
        if action == 'note':
            return self.note_post(payload)
        request = {'action': action, **payload}
        if production_gate.PROFILE == 'production':
            self.device_respond(device_request(request, origin=self.headers.get('Origin')))
        else:
            self.device_respond(device_request(request))

    def note_post(self, payload):
        # Local metadata only. Keep the existing exact Origin, administrator
        # and production TLS/gate checks. Never forward a note to the helper.
        origin = self.headers.get('Origin')
        if not http_write_gate(origin, mutation=True):
            return self.device_respond(device_error('mutation_disabled', 'not_executed'))
        snapshot = device_request({'action': 'list'})
        if not snapshot['ok']:
            return self.device_respond(snapshot)
        row = next((r for r in snapshot['authorized'] if r['ref'] == payload['ref']), None)
        if snapshot['revision'] != payload['revision'] or not row:
            return self.device_respond(device_error('state_conflict'))
        if (snapshot.get('mode') != 'live' or not snapshot['capabilities']['revoke']
                or not row.get('noteKey') or not http_write_gate(origin, mutation=True)):
            return self.device_respond(device_error('mutation_disabled', 'not_executed'))
        try:
            device_notes.update(row['noteKey'], payload['note'])
        except (OSError, ValueError, TypeError, RecursionError):
            return self.device_respond({'ok': False, 'error': 'note_unavailable', 'outcome': 'unknown'})
        self.device_respond({'ok': True, 'outcome': 'success'})

    def certificate_action(self):
        return (self.is_admin() and self.headers.get_all('X-AAM-Certificate-Action')==['1']
                and self.headers.get_all('Sec-Fetch-Site') in (None,['same-origin']))

    def certificate_post(self,path):
        if not self.certificate_action():
            return self.respond(403,b'')
        if path==CERTIFICATE_BASE+'/check':
            CERTIFICATES.request()
            return self.respond(202,b'')
        if self.headers.get_all('Content-Type')!=['application/octet-stream'] or self.headers.get_all('Transfer-Encoding'):
            return self.respond(415,b'')
        lengths=self.headers.get_all('Content-Length')
        if not lengths or len(lengths)!=1 or not re.fullmatch(r'[0-9]{1,5}',lengths[0]):
            return self.respond(400,b'')
        size=int(lengths[0])
        if not 0<size<=MAX_CERT:
            return self.respond(413,b'')
        try:
            self.connection.settimeout(3)
            raw=self.rfile.read(size)
            if len(raw)!=size:
                raise ValueError('truncated input')
            _,info=inspect_certificate(raw)
        except ERRORS:
            return self.respond(400,b'')
        report,_=CERTIFICATES.snapshot()
        relations=[]
        for service in (report or {}).get('services',[]):
            for item in service['targets']:
                cert=item['certificate']
                relations.append({'service':service['service'],
                                  'sameAsPresented':cert is not None and cert['sha256']==info['sha256'],
                                  'sanMatch':san_matches(info,item['target'])})
        return self.respond(200,json.dumps({'certificate':info,'relations':relations,'source':'import_preview','trustChanged':False}).encode(),'application/json')

    def do_POST(self):
        path = device_path(self.path)
        if path in (CERTIFICATE_BASE+'/check',CERTIFICATE_BASE+'/inspect'):
            return self.certificate_post(path)
        if path in tuple(DEVICE_BASE + '/' + action for action in (*DEVICE_ACTIONS, "note")):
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
            except (OSError, ValueError, http.client.HTTPException):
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
                         "default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'unsafe-inline'; "
                         "connect-src 'self'; frame-ancestors 'self'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        pass


class LocalServer(socketserver.UnixStreamServer):
    def handle_error(self, request, client_address):
        # Never emit HTTP headers, request bodies or traceback locals.
        pass


def main():
    path = Path(sys.argv[1])
    if path.exists() or path.is_symlink():
        if not stat.S_ISSOCK(path.lstat().st_mode):
            raise RuntimeError('Gateway socket path is already occupied')
        # Refuse to replace an active or inaccessible listener; only a stale socket.
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as probe:
            probe.settimeout(1)
            if probe.connect_ex(str(path)) != errno.ECONNREFUSED:
                raise RuntimeError('Gateway socket already in use or inaccessible')
        path.unlink()

    def stop(signum, frame):
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, stop)
    os.umask(0o177)
    with LocalServer(str(path), Handler) as server:
        try:
            NETWORK.start()
            CERTIFICATES.start()
            server.serve_forever()
        finally:
            CERTIFICATES.stop()
            NETWORK.stop()
            path.unlink(missing_ok=True)


if __name__ == '__main__':
    main()
