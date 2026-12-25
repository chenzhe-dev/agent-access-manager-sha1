"""Incremental socket-activation tests; no production unit, UID or token."""
import errno
import http.client
import importlib.util
import json
import os
from pathlib import Path
import socket
import struct
import tempfile
import threading
import types
import unittest
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    'token_activation', ROOT / 'adapters/fnos/server/token-server.py')
token = importlib.util.module_from_spec(spec)
spec.loader.exec_module(token)


def listener_fixture(family=socket.AF_UNIX, kind=socket.SOCK_STREAM, accepting=1):
    listener = MagicMock()
    listener.family = family
    listener.getsockname.return_value = '/unused/test-token.sock'
    listener.getsockopt.side_effect = lambda level, option: {
        socket.SO_TYPE: kind, socket.SO_ACCEPTCONN: accepting,
    }[option]
    listener.__enter__.return_value = listener
    return listener


class ActivationTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {
            'LISTEN_PID': str(os.getpid()), 'LISTEN_FDS': '1',
        })
        env.start()
        self.addCleanup(env.stop)

    def test_main_adopts_only_fd_three_and_never_allocates_or_rebinds(self):
        listener = listener_fixture()

        def serve(server):
            self.assertIs(server.socket, listener)
            self.assertEqual(server.address_family, socket.AF_UNIX)
            self.assertEqual(server.server_address, listener.getsockname.return_value)
            self.assertIs(server.RequestHandlerClass, token.Handler)

        with patch.object(token.socket, 'socket', return_value=listener) as create, \
                patch.object(token.LocalServer, 'serve_forever', autospec=True,
                             side_effect=serve) as loop:
            token.main()
            create.assert_called_once_with(fileno=3)
            loop.assert_called_once()
        listener.bind.assert_not_called()
        listener.listen.assert_not_called()
        listener.__exit__.assert_called_once()

    def test_activation_environment_is_required_before_opening_fd(self):
        for pid, fds in [(None, '1'), ('0', '1'), (str(os.getpid()), None),
                         (str(os.getpid()), '0'), (str(os.getpid()), '2')]:
            with self.subTest(pid=pid, fds=fds), patch.dict(os.environ, {}, clear=False):
                for name, value in [('LISTEN_PID', pid), ('LISTEN_FDS', fds)]:
                    if value is None:
                        os.environ.pop(name, None)
                    else:
                        os.environ[name] = value
                with patch.object(token.socket, 'socket') as create:
                    with self.assertRaisesRegex(RuntimeError, 'expected one systemd socket'):
                        token.main()
                    create.assert_not_called()

    def test_wrong_family_type_or_non_listener_rejected_and_fd_closed(self):
        for family, kind, accepting in [
            (socket.AF_INET, socket.SOCK_STREAM, 1),
            (socket.AF_UNIX, socket.SOCK_DGRAM, 1),
            (socket.AF_UNIX, socket.SOCK_STREAM, 0),
        ]:
            with self.subTest(family=family, kind=kind, accepting=accepting):
                listener = listener_fixture(family, kind, accepting)
                with patch.object(token.socket, 'socket', return_value=listener), \
                        patch.object(token.LocalServer, 'serve_forever') as loop:
                    with self.assertRaisesRegex(RuntimeError, 'invalid listener'):
                        token.main()
                    loop.assert_not_called()
                listener.__exit__.assert_called_once()
                listener.bind.assert_not_called()
                listener.listen.assert_not_called()

    def test_missing_or_invalid_fd_has_no_fallback_socket(self):
        with patch.object(token.socket, 'socket', side_effect=OSError(errno.EBADF, 'bad fd')) as create:
            with self.assertRaises(OSError):
                token.main()
            create.assert_called_once_with(fileno=3)

    def test_loop_exit_and_restart_adopt_new_process_fd_without_path_cleanup(self):
        first, second = listener_fixture(), listener_fixture()
        with patch.object(token.socket, 'socket', side_effect=[first, second]) as create, \
                patch.object(token.LocalServer, 'serve_forever', autospec=True,
                             side_effect=[KeyboardInterrupt(), None]) as loop:
            with self.assertRaises(KeyboardInterrupt):
                token.main()
            token.main()
            self.assertEqual(create.call_count, 2)
            for call in create.call_args_list:
                self.assertEqual(call.kwargs, {'fileno': 3})
            self.assertIs(loop.call_args_list[0].args[0].socket, first)
            self.assertIs(loop.call_args_list[1].args[0].socket, second)
        for listener in (first, second):
            listener.__exit__.assert_called_once()
            listener.bind.assert_not_called()
            listener.listen.assert_not_called()

    def test_peer_uid_is_checked_before_handler(self):
        server = token.LocalServer(listener_fixture())
        peer = MagicMock()
        with patch.object(token.pwd, 'getpwnam', return_value=types.SimpleNamespace(pw_uid=1234)) as lookup:
            peer.getsockopt.return_value = struct.pack('3i', 10, 1234, 99)
            self.assertTrue(server.verify_request(peer, None))
            peer.getsockopt.assert_called_with(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize('3i'))
            peer.getsockopt.return_value = struct.pack('3i', 10, 1235, 99)
            self.assertFalse(server.verify_request(peer, None))
            lookup.assert_called_with('codex-mobile-link')
        with patch.object(token.pwd, 'getpwnam', side_effect=KeyError):
            self.assertFalse(server.verify_request(peer, None))
        peer.getsockopt.side_effect = OSError(errno.EBADF, 'bad fd')
        self.assertFalse(server.verify_request(peer, None))

    def test_unit_keeps_unix_only_sandbox(self):
        unit = (ROOT / 'deploy/systemd/codex-mobile-link-token.service').read_text()
        self.assertEqual([line for line in unit.splitlines()
                          if line.startswith('RestrictAddressFamilies=')],
                         ['RestrictAddressFamilies=AF_UNIX'])
        self.assertIn('User=nas-codex\n', unit)
        self.assertIn('NoNewPrivileges=yes\n', unit)


class RealUnixActivationTests(unittest.TestCase):
    """Kernel socket/peer tests, skipped only if Unix sockets are unavailable."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'token.sock'
        self.config = Path(folder.name) / 'test.json'
        self.config.write_text(json.dumps({'AUTH_TOKEN': 'test-only-token'}))
        config = patch.object(token, 'CONFIG', self.config)
        config.start()
        self.addCleanup(config.stop)
        env = patch.dict(os.environ, {'AAM_ADMIN_UID': '1000'})
        env.start()
        self.addCleanup(env.stop)
        try:
            self.owner = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            self.addCleanup(self.owner.close)
            self.owner.bind(str(self.path))
            self.owner.listen()
        except OSError as exc:
            if exc.errno in (errno.EPERM, errno.EACCES, errno.EAFNOSUPPORT):
                self.skipTest(f'AF_UNIX unavailable in test environment: {exc}')
            raise

    def request(self, allowed_uid):
        # Dup models systemd preserving its listening FD across service stops.
        with socket.socket(fileno=os.dup(self.owner.fileno())) as fd, \
                token.LocalServer(fd) as server, \
                patch.object(token.pwd, 'getpwnam',
                             return_value=types.SimpleNamespace(pw_uid=allowed_uid)):
            server.timeout = 2
            thread = threading.Thread(target=server.handle_request, daemon=True)
            thread.start()
            try:
                with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
                    client.settimeout(2)
                    client.connect(str(self.path))
                    client.sendall(
                        b'POST /copy HTTP/1.0\r\n'
                        b'X-Trim-Userid: 1000\r\nX-Trim-Isadmin: true\r\n'
                        b'X-Codex-Mobile-Link-Token: 1\r\nContent-Length: 0\r\n\r\n')
                    response = http.client.HTTPResponse(client)
                    try:
                        response.begin()
                        return response.status, response.read()
                    finally:
                        response.close()
            finally:
                thread.join(3)
                self.assertFalse(thread.is_alive(), 'request worker did not stop')

    def test_real_listener_token_and_restart(self):
        self.assertEqual(self.request(os.getuid()), (200, b'test-only-token'))
        self.assertTrue(self.path.is_socket())
        self.assertEqual(self.owner.getsockopt(socket.SOL_SOCKET, socket.SO_ACCEPTCONN), 1)
        self.config.write_text(json.dumps({'AUTH_TOKEN': 'test-only-after-restart'}))
        self.assertEqual(self.request(os.getuid()), (200, b'test-only-after-restart'))

    def test_real_peer_uid_not_expected_is_rejected(self):
        # Real SO_PEERCRED, but a synthetic expected account; no user creation.
        with self.assertRaises((http.client.RemoteDisconnected, ConnectionResetError, BrokenPipeError)):
            self.request(os.getuid() + 1)


if __name__ == '__main__':
    unittest.main()
