import http.client
import json
import os
from pathlib import Path
import signal
import socket
import socketserver
import stat
import subprocess
import sys
from http.server import BaseHTTPRequestHandler

from linkprobe import PORT, public_addresses, websocket_ready

BASE = '/app/codex-mobile-link'
HERE = Path(__file__).resolve().parent
HTML = (HERE / 'index.html').read_bytes()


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
        elif self.path in (BASE, BASE + '/', '/'):
            self.respond(200, HTML, 'text/html; charset=utf-8')
        elif self.path in (BASE + '/current', '/current'):
            result = current_link()
            self.respond(200 if 'url' in result else 503, json.dumps(result).encode(), 'application/json')
        else:
            self.respond(404, b'')

    def do_POST(self):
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
