"""P2 tests use synthetic data and fake IPC; real upstream tests are separate."""
import io
import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import Mock, patch

from test_fnos import app, handler, ADMIN, load

HELPER = load('aam_p2_device', Path(__file__).resolve().parents[1] /
              'adapters/fnos/device/device-service.py')
REF = 'a' * 64
REV = 'b' * 64
ROUTE = app.BASE + app.DEVICE_BASE
ORIGIN = 'https://nas.example.invalid:5443'
HEADERS = ADMIN + [('Origin', ORIGIN), ('Sec-Fetch-Site', 'same-origin'),
                   ('X-AAM-Device-Action', '1'), ('Content-Type', 'application/json')]
RECORD = {'ref': REF, 'deviceType': 'android', 'requestedAt': 123,
          'approvedAt': None, 'lastSeenAt': None}


def listing():
    return {'ok': True, 'revision': REV, 'pending': [RECORD.copy()], 'authorized': [],
            'capabilities': HELPER.CAPABILITIES.copy(), 'source': 'persisted',
            'runtime': 'unconfirmed', 'observedAt': 123}


def post(headers=HEADERS, body=None, action='approve'):
    raw = json.dumps({'ref': REF, 'revision': REV}).encode() if body is None else body
    obj = handler(app.Handler, ROUTE + '/' + action, headers + [('Content-Length', str(len(raw)))])
    obj.connection = Mock()
    obj.rfile = io.BytesIO(raw)
    return obj


class DeviceGatewayTests(unittest.TestCase):
    def setUp(self):
        profile=patch.object(app.production_gate,'PROFILE','isolated-test')
        profile.start()
        self.addCleanup(profile.stop)
        self.env = patch.dict('os.environ', {'AAM_ADMIN_UID': '1000', 'AAM_DEVICE_ADMIN_ORIGIN': ORIGIN})
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_query_requires_admin_including_unique_headers(self):
        with patch.object(app, 'device_request') as call:
            for headers in ([], ADMIN + [('X-Trim-Userid', '1000')], [('X-Trim-Isadmin', 'true')]):
                obj = handler(app.Handler, ROUTE + '/devices', headers)
                obj.do_GET()
                self.assertEqual(obj.result[0], 403)
            call.assert_not_called()

    def test_list_and_capabilities_are_distinct(self):
        with patch.object(app, 'device_request', return_value=listing()):
            for endpoint in ('devices', 'capabilities'):
                obj = handler(app.Handler, ROUTE + '/' + endpoint, ADMIN)
                obj.do_GET()
                self.assertEqual(obj.result[0], 200)
                self.assertEqual('pending' in json.loads(obj.result[1]), endpoint == 'devices')

    def test_helper_failure_is_not_empty_success(self):
        with patch.object(app, 'device_request', return_value=app.device_error('state_unavailable')):
            obj = handler(app.Handler, ROUTE + '/devices', ADMIN)
            obj.do_GET()
            self.assertEqual(obj.result[0], 503)
            self.assertNotIn('pending', json.loads(obj.result[1]))

    def test_csrf_and_identity_rejected(self):
        variants = [HEADERS[2:], HEADERS + [('Origin', ORIGIN)],
                    HEADERS + [('X-Trim-Isadmin', 'true')],
                    [(k, v) for k, v in HEADERS if k != 'Origin'],
                    [(k, v) for k, v in HEADERS if k != 'X-AAM-Device-Action'],
                    [(k, 'cross-site' if k == 'Sec-Fetch-Site' else v) for k, v in HEADERS],
                    [(k, 'https://evil.invalid' if k == 'Origin' else v) for k, v in HEADERS]]
        with patch.object(app, 'device_request') as call:
            for headers in variants:
                obj = post(headers)
                obj.do_POST()
                self.assertEqual(obj.result[0], 403)
            call.assert_not_called()

    def test_no_config_fails_closed(self):
        with patch.dict('os.environ', {'AAM_DEVICE_ADMIN_ORIGIN': ''}), patch.object(app, 'device_request') as call:
            obj = post()
            obj.do_POST()
            self.assertEqual(obj.result[0], 403)
            call.assert_not_called()

    def test_bad_payloads_never_call_helper(self):
        with patch.object(app, 'device_request') as call:
            for raw in (b'{}', b'[]', b'{"ref":"; touch /tmp/injection","revision":"bad"}',
                        b'{"ref":"a","ref":"b","revision":"c"}', b'\xff', b'{' ):
                obj = post(body=raw)
                obj.do_POST()
                self.assertEqual(obj.result[0], 400)
            obj = post(body=b'x' * 1025)
            obj.do_POST()
            self.assertEqual(obj.result[0], 413)
            call.assert_not_called()

    def test_duplicate_length_and_transfer_encoding_rejected(self):
        with patch.object(app, 'device_request') as call:
            for extra in [('Content-Length', '4'), ('Transfer-Encoding', 'chunked')]:
                obj = post(HEADERS + [extra])
                obj.do_POST()
                self.assertEqual(obj.result[0], 400)
            call.assert_not_called()

    def test_actions_return_disabled_conflict_or_timeout(self):
        for code, status in [('mutation_disabled', 503), ('state_conflict', 409), ('timeout', 504)]:
            with patch.object(app, 'device_request', return_value=app.device_error(code)) as call:
                for action in ('approve', 'deny', 'revoke'):
                    obj = post(action=action)
                    obj.do_POST()
                    self.assertEqual(obj.result[0], status)
                    call.assert_called_with({'action': action, 'ref': REF, 'revision': REV})

    def test_socket_unavailable_and_timeout(self):
        for exc, code in [(OSError(), 'helper_unavailable'), (TimeoutError(), 'timeout')]:
            with patch.object(app.socket, 'socket', side_effect=exc):
                self.assertEqual(app.device_request({'action': 'list'})['error'], code)

    def test_http_transport_preserves_partial_and_unknown(self):
        req = {'action': 'revoke', 'ref': REF, 'revision': REV}
        conn = Mock()
        conn.__enter__ = Mock(return_value=conn)
        conn.__exit__ = Mock(return_value=False)
        partial = {'ok': False, 'error': 'operation_failed', 'outcome': 'partial', 'persistence': 'confirmed',
                   'runtime': 'confirmed', 'push': 'pending'}
        success = {'ok': True, 'outcome': 'success', 'persistence': 'confirmed', 'runtime': 'confirmed', 'push': 'confirmed'}
        with patch.dict('os.environ', {'AAM_DEVICE_ADMIN_TEST_WRITES': '1'}), patch.object(app.socket, 'socket', return_value=conn):
            for body, status in [(partial, 503), (success, 200)]:
                conn.makefile.return_value = io.BytesIO(json.dumps(body).encode() + b'\n')
                obj = post(action='revoke')
                obj.do_POST()
                self.assertEqual(obj.result[0], status)
                self.assertEqual(json.loads(obj.result[1]), body)
            conn.makefile.return_value = io.BytesIO(b'not json')
            self.assertEqual(app.device_request(req)['outcome'], 'unknown')
            conn.sendall.side_effect = TimeoutError()
            self.assertEqual(app.device_request(req)['outcome'], 'unknown')
        with patch.dict('os.environ', {'AAM_DEVICE_ADMIN_TEST_WRITES': '0'}), patch.object(app.socket, 'socket') as call:
            self.assertEqual(app.device_request(req)['error'], 'mutation_disabled')
            call.assert_not_called()

    def test_malformed_helper_success_does_not_leak(self):
        conn = Mock()
        conn.__enter__ = Mock(return_value=conn)
        conn.__exit__ = Mock(return_value=False)
        stream = io.BytesIO(json.dumps({'ok': True, 'deviceToken': 'test-secret'}).encode() + b'\n')
        conn.makefile.return_value = stream
        with patch.object(app.socket, 'socket', return_value=conn):
            self.assertEqual(app.device_request({'action': 'list'})['error'], 'helper_unavailable')


class DeviceHelperTests(unittest.TestCase):
    def setUp(self):
        profile=patch.object(HELPER.production_gate,'PROFILE','isolated-test')
        profile.start()
        self.addCleanup(profile.stop)

    def test_query_uses_fixed_argv_and_sanitized_environment(self):
        result = subprocess.CompletedProcess([], 0, json.dumps({
            'revision': REV, 'pending': [RECORD], 'authorized': []}).encode())
        with patch.object(HELPER.subprocess, 'run', return_value=result) as run:
            reply = HELPER.dispatch({'action': 'list'})
            self.assertTrue(reply['ok'])
            self.assertEqual(reply['pending'], [RECORD])
            self.assertEqual(run.call_args.args[0], [HELPER.NODE, str(HELPER.HERE / 'device-query.mjs'), HELPER.ROOT])
            self.assertEqual(run.call_args.kwargs['env']['CODEX_DATA_DIR'], HELPER.DATA)
            self.assertNotIn('AUTH_TOKEN', run.call_args.kwargs['env'])
            self.assertNotIn('shell', run.call_args.kwargs)

    def test_query_failure_timeout_version_mismatch_and_leak(self):
        for stdout, code in [(b'not json', 'state_unavailable'),
                            (b'{"error":"upstream_version_mismatch"}', 'upstream_version_mismatch'),
                            (json.dumps({'revision': REV, 'pending': [{**RECORD, 'secretHash': 'test-only'}],
                                         'authorized': []}).encode(), 'state_unavailable')]:
            with patch.object(HELPER.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, stdout)):
                self.assertEqual(HELPER.query()['error'], code)
        with patch.object(HELPER.subprocess, 'run', side_effect=subprocess.TimeoutExpired([], 3)):
            self.assertEqual(HELPER.query()['error'], 'timeout')

    def test_action_conflict_and_repeat_never_write(self):
        with patch.object(HELPER, 'query', return_value=listing()), patch.object(HELPER.subprocess, 'run') as run:
            for action in ('approve', 'deny'):
                for _ in range(2):
                    result = HELPER.dispatch({'action': action, 'ref': REF, 'revision': REV})
                    self.assertEqual(result['error'], 'mutation_disabled')
                    self.assertEqual(result['persistence'], 'not_attempted')
            for req in [{'action': 'revoke', 'ref': REF, 'revision': REV},
                        {'action': 'approve', 'ref': REF, 'revision': 'c' * 64},
                        {'action': 'deny', 'ref': 'd' * 64, 'revision': REV}]:
                self.assertEqual(HELPER.dispatch(req)['error'], 'state_conflict')
            run.assert_not_called()

    def test_injection_and_extra_fields_rejected(self):
        with patch.object(HELPER, 'query') as query:
            for req in [{'action': 'list; id'}, {'action': []},
                        {'action': 'approve', 'ref': '$(id)', 'revision': REV},
                        {'action': 'list', 'path': '/tmp'}]:
                self.assertEqual(HELPER.dispatch(req)['error'], 'invalid_request')
            query.assert_not_called()

    def test_review_live_query_never_forwards_writes_and_hides_capabilities(self):
        import stat
        import struct
        conn = Mock()
        conn.__enter__ = Mock(return_value=conn)
        conn.__exit__ = Mock(return_value=False)
        conn.getsockopt.return_value = struct.pack('3i', 2, 1000, 1000)
        body = {**listing(), 'pending': [{**RECORD, 'browserType': 'chrome', 'noteKey': None}], 'protocol': HELPER.PROTOCOL, 'push': 'confirmed', 'capabilities': HELPER.LIVE_CAPABILITIES}
        with patch.dict('os.environ', {'AAM_DEVICE_ADMIN_REVIEW_QUERY': '1'}), \
                patch.object(HELPER.os, 'getuid', return_value=1000), \
                patch.object(HELPER, 'verify_patched', return_value=True), \
                patch.object(HELPER.os, 'lstat', side_effect=lambda path: Mock(st_mode=(stat.S_IFDIR | 0o700) if path == HELPER.DATA else (stat.S_IFSOCK | 0o600), st_uid=1000)), \
                patch.object(HELPER.socket, 'socket', return_value=conn):
            for action in ('list', 'approve', 'deny', 'revoke'):
                conn.makefile.return_value = io.BytesIO(json.dumps(body).encode() + b'\n')
                req = {'action': action} if action == 'list' else {'action': action, 'ref': REF, 'revision': REV}
                result = HELPER.dispatch(req)
                if action == 'list':
                    self.assertEqual(result['capabilities'], HELPER.CAPABILITIES)
                else:
                    self.assertIn(result['error'], ('mutation_disabled', 'state_conflict'))
                conn.sendall.assert_called_with(b'{"action":"list"}\n')
            conn.makefile.return_value = io.BytesIO(json.dumps({**body, 'pending': [{**RECORD, 'secretHash': 'test-only'}]}).encode() + b'\n')
            self.assertEqual(HELPER.dispatch({'action': 'list'})['error'], 'state_unavailable')
            conn.getsockopt.return_value = struct.pack('3i', 2, 2000, 2000)
            self.assertEqual(HELPER.dispatch({'action': 'list'})['error'], 'state_unavailable')

    def test_patched_write_gate_and_no_retry(self):
        live = {**listing(), 'protocol': HELPER.PROTOCOL, 'push': 'confirmed', 'capabilities': HELPER.LIVE_CAPABILITIES}
        success = {'ok': True, 'outcome': 'success', 'persistence': 'confirmed', 'runtime': 'confirmed', 'push': 'not_applicable'}
        req = {'action': 'approve', 'ref': REF, 'revision': REV}
        with patch.dict('os.environ', {'AAM_DEVICE_ADMIN_MODE': 'patched', 'AAM_DEVICE_ADMIN_TEST_WRITES': '1'}), \
                patch.object(HELPER, 'current_query', return_value=live), patch.object(HELPER, 'live_request', return_value=success) as call:
            self.assertEqual(HELPER.dispatch(req), success)
            call.assert_called_once_with(req)
            call.reset_mock()
            self.assertEqual(HELPER.dispatch({**req, 'revision': 'c' * 64})['error'], 'state_conflict')
            call.assert_not_called()
            call.return_value = HELPER.uncertain('timeout')
            self.assertEqual(HELPER.dispatch(req)['outcome'], 'unknown')
            call.assert_called_once_with(req)
        with patch.dict('os.environ', {'AAM_DEVICE_ADMIN_MODE': 'patched', 'AAM_DEVICE_ADMIN_TEST_WRITES': '0'}), \
                patch.object(HELPER, 'current_query', return_value=live), patch.object(HELPER, 'live_request') as call:
            self.assertEqual(HELPER.dispatch(req)['error'], 'mutation_disabled')
            call.assert_not_called()

    def test_pinned_version_mismatch_fails_closed(self):
        with patch.object(HELPER, 'verify_patched', return_value=False), patch.object(HELPER.socket, 'socket') as conn:
            self.assertEqual(HELPER.live_request({'action': 'list'})['error'], 'upstream_version_mismatch')
            conn.assert_not_called()

    def test_live_mutation_response_validation(self):
        import stat
        import struct
        conn = Mock()
        conn.__enter__ = Mock(return_value=conn)
        conn.__exit__ = Mock(return_value=False)
        conn.getsockopt.return_value = struct.pack('3i', 2, 1000, 1000)
        partial = {'ok': False, 'error': 'operation_failed', 'outcome': 'partial', 'persistence': 'confirmed',
                   'runtime': 'confirmed', 'push': 'pending'}
        req = {'action': 'revoke', 'ref': REF, 'revision': REV}
        with patch.object(HELPER, 'verify_patched', return_value=True), patch.object(HELPER.os, 'getuid', return_value=1000), \
                patch.object(HELPER.os, 'lstat', side_effect=lambda path: Mock(st_mode=(stat.S_IFDIR | 0o700) if path == HELPER.DATA else (stat.S_IFSOCK | 0o600), st_uid=1000)), \
                patch.object(HELPER.socket, 'socket', return_value=conn):
            conn.makefile.return_value = io.BytesIO(json.dumps(partial).encode() + b'\n')
            self.assertEqual(HELPER.live_request(req), partial)
            conn.makefile.return_value = io.BytesIO(json.dumps({**partial, 'secretHash': 'test-secret'}).encode() + b'\n')
            self.assertEqual(HELPER.live_request(req)['outcome'], 'unknown')
            conn.sendall.side_effect = TimeoutError()
            self.assertEqual(HELPER.live_request(req), HELPER.uncertain('timeout'))

    def test_unix_peer_uid_enforced_before_read(self):
        import struct
        obj = HELPER.Handler.__new__(HELPER.Handler)
        obj.request = Mock()
        obj.request.getsockopt.return_value = struct.pack('3i', 2, 123, 123)
        obj.rfile = Mock()
        obj.wfile = Mock()
        with patch.object(HELPER.pwd, 'getpwnam', return_value=Mock(pw_uid=987)):
            obj.handle()
        obj.rfile.readline.assert_not_called()
        obj.wfile.write.assert_not_called()

    def test_unix_peer_allowed_and_bounded_frame(self):
        import struct
        obj = HELPER.Handler.__new__(HELPER.Handler)
        obj.request = Mock()
        obj.request.getsockopt.return_value = struct.pack('3i', 2, 987, 982)
        obj.rfile = io.BytesIO(b'{"action":"list"}\n')
        obj.wfile = io.BytesIO()
        with patch.object(HELPER.pwd, 'getpwnam', return_value=Mock(pw_uid=987)), patch.object(HELPER, 'query', return_value=listing()):
            obj.handle()
        self.assertEqual(json.loads(obj.wfile.getvalue()), listing())

    def test_unix_frame_too_long(self):
        import struct
        obj = HELPER.Handler.__new__(HELPER.Handler)
        obj.request = Mock()
        obj.request.getsockopt.return_value = struct.pack('3i', 2, 987, 982)
        obj.rfile = io.BytesIO(b'x' * (HELPER.MAX_REQUEST + 1) + b'\n')
        obj.wfile = io.BytesIO()
        with patch.object(HELPER.pwd, 'getpwnam', return_value=Mock(pw_uid=987)), patch.object(HELPER, 'query') as query:
            obj.handle()
        self.assertEqual(json.loads(obj.wfile.getvalue())['error'], 'invalid_request')
        query.assert_not_called()
