import json
import os
import socket
import pwd
import struct
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from socketserver import BaseServer

BASE = '/app/codex-mobile-link'
CONFIG = Path(os.environ.get('AAM_CODEX_CONFIG', '/home/nas-codex/codex-mobile/codex.config.json'))

class Handler(BaseHTTPRequestHandler):
    def address_string(self):
        return "fnOS gateway"

    def respond(self, status, content='', mime='text/plain'):
        body = content.encode()
        self.send_response(status)
        self.send_header('Content-Type', mime + '; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Security-Policy', "default-src 'none'; script-src 'unsafe-inline'; connect-src 'self'; style-src 'unsafe-inline'; frame-ancestors 'self'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(body)

    def authorized(self):
        return self.headers.get_all('X-Trim-Userid') == [os.environ.get('AAM_ADMIN_UID', '1000')] and self.headers.get_all('X-Trim-Isadmin') == ['true']

    def do_GET(self):
        self.respond(404)

    def do_POST(self):
        if not self.authorized() or self.headers.get('X-Codex-Mobile-Link-Token') != '1' or self.headers.get('Sec-Fetch-Site') not in (None, 'same-origin'):
            return self.respond(403)
        if self.path not in (BASE + '/copy', '/copy'):
            return self.respond(404)
        try:
            token = json.loads(CONFIG.read_text())['AUTH_TOKEN']
        except (OSError, ValueError, KeyError):
            return self.respond(503)
        if not isinstance(token, str) or not token or len(token.encode()) > 8192:
            return self.respond(503)
        self.respond(200, token)

    def log_message(self, fmt, *args):
        pass

class LocalServer(HTTPServer):
    address_family = socket.AF_UNIX

    def __init__(self, listener):
        # TCPServer.__init__ creates a socket even with bind_and_activate=False.
        # systemd already owns/binds the listener; adopt it without allocating
        # another socket (in particular, no AF_INET under the AF_UNIX sandbox).
        if (listener.family != socket.AF_UNIX
                or listener.getsockopt(socket.SOL_SOCKET, socket.SO_TYPE) != socket.SOCK_STREAM
                or listener.getsockopt(socket.SOL_SOCKET, socket.SO_ACCEPTCONN) != 1):
            raise RuntimeError('invalid listener')
        BaseServer.__init__(self, listener.getsockname(), Handler)
        self.socket = listener

    def verify_request(self, request, client_address):
        try:
            _, uid, _ = struct.unpack('3i', request.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize('3i')))
            return uid == pwd.getpwnam('codex-mobile-link').pw_uid
        except (OSError, KeyError):
            return False

    def handle_error(self, request, client_address):
        # Request data, authorization headers and traceback locals are not logged.
        pass


def main():
    if os.environ.get('LISTEN_PID') != str(os.getpid()) or os.environ.get('LISTEN_FDS') != '1':
        raise RuntimeError('expected one systemd socket')
    # The context owns this process's inherited FD and closes it on startup
    # failure or normal exit. It must not bind, listen again or unlink the path.
    with socket.socket(fileno=3) as listener:
        LocalServer(listener).serve_forever()


if __name__ == '__main__':
    main()
