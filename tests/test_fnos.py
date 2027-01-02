"""Offline route, permission and configuration checks; no production services."""
import importlib.util
from email.message import Message
import io
import json
import os
from pathlib import Path
import tempfile
import sys
import types
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / 'adapters/fnos/server'
sys.path.insert(0,str(SERVER))
# Load shared policy before the linkprobe sys.modules fixture restores modules.
import production_gate


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


fake_probe = types.ModuleType('linkprobe')
fake_probe.PORT = 3443
fake_probe.public_addresses = lambda: []
fake_probe.websocket_ready = lambda *args: False
with patch.dict('sys.modules', {'linkprobe': fake_probe}):
    app = load('aam_test_server', SERVER / 'server.py')
    repair = load('aam_test_repair', ROOT / 'adapters/fnos/repair/repair.py')
token_app = load('aam_test_token', SERVER / 'token-server.py')


def handler(cls, path, headers=()):
    obj = cls.__new__(cls)
    obj.path = path
    obj.headers = Message()
    for name, value in headers:
        obj.headers[name] = value
    obj.respond = lambda *args: setattr(obj, 'result', args)
    return obj


ADMIN = [('X-Trim-Userid', '1000'), ('X-Trim-Isadmin', 'true')]
TOKEN_HEADERS = ADMIN + [('X-Codex-Mobile-Link-Token', '1')]


class GatewayTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {'AAM_ADMIN_UID': '1000'})
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_anonymous_cannot_read_page_or_token(self):
        for method, path in [('do_GET', '/'), ('do_POST', '/copy-token')]:
            obj = handler(app.Handler, path)
            getattr(obj, method)()
            self.assertEqual(obj.result[0], 403)

    def test_duplicate_identity_header_is_rejected(self):
        obj = handler(app.Handler, '/', ADMIN + [('X-Trim-Userid', '1000')])
        obj.do_GET()
        self.assertEqual(obj.result[0], 403)

    def test_device_assets_are_admin_only_and_allowlisted(self):
        route = app.BASE + '/device-ui/api.mjs'
        for path, headers, expected in [(route, [], 403), (route, ADMIN, 200),
                                        (app.BASE + '/device-ui/../server.py', ADMIN, 404)]:
            obj = handler(app.Handler, path, headers)
            obj.do_GET()
            self.assertEqual(obj.result[0], expected)
        self.assertIn(b'device-management', app.HTML)
        self.assertIn(b'/device-ui/controller.mjs', app.HTML)

    def test_admin_page_contains_integrated_copy_action(self):
        obj = handler(app.Handler, '/', ADMIN)
        obj.do_GET()
        self.assertEqual(obj.result[0], 200)
        self.assertIn(b'id="copy-token"', obj.result[1])
        self.assertIn(b'id="url" readonly dir="ltr" hidden', obj.result[1])
        self.assertNotIn(b'https://[', obj.result[1])
        asset = handler(app.Handler, app.BASE + '/dashboard-ui/api.mjs', ADMIN)
        asset.do_GET()
        self.assertIn(b"/copy-token", asset.result[1])

    def test_dashboard_assets_have_fixed_admin_only_routes_and_mime(self):
        for name, mime in [('api.mjs', 'text/javascript; charset=utf-8'),
                           ('style.css', 'text/css; charset=utf-8'), ('logo.png', 'image/png')]:
            path = app.BASE + '/dashboard-ui/' + name
            for headers, expected in [([], 403), (ADMIN, 200)]:
                obj = handler(app.Handler, path, headers)
                obj.do_GET()
                self.assertEqual(obj.result[0], expected)
                if expected == 200:
                    self.assertEqual(obj.result[2], mime)
            bad = handler(app.Handler, app.BASE + '/dashboard-ui/../server.py', ADMIN)
            bad.do_GET()
            self.assertEqual(bad.result[0], 404)

    def test_cross_site_copy_request_is_rejected(self):
        obj = handler(app.Handler, '/copy-token', ADMIN + [
            ('X-Codex-Link-Repair', '1'), ('Sec-Fetch-Site', 'cross-site')])
        obj.do_POST()
        self.assertEqual(obj.result[0], 403)

    def test_copy_requires_explicit_action_header(self):
        obj = handler(app.Handler, '/copy-token', ADMIN)
        obj.do_POST()
        self.assertEqual(obj.result[0], 403)

    def test_no_public_address_is_reported(self):
        report={'address':{'status':'abnormal','reason':'no_candidate'},'service':{'port':3443},'repairable':False}
        with patch.object(app, 'network_diagnostic', return_value=report):
            self.assertIn('error', app.current_link())

    def test_address_only_returned_after_readiness_check(self):
        report={'url':'https://[2001:db8::2]:3443/','ready':True}
        with patch.object(app, 'network_diagnostic', return_value=report) as call:
            self.assertEqual(app.current_link(), {'url': report['url'],'diagnostic':{'ready':True}})
            call.assert_called_once_with(reveal=True)

    def test_unready_service_is_repairable(self):
        report={'address':{'status':'normal','reason':None},'service':{'port':3443},'repairable':True}
        with patch.object(app, 'network_diagnostic', return_value=report):
            self.assertTrue(app.current_link()['repairable'])


class TokenTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {'AAM_ADMIN_UID': '1000'})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.config = Path(self.directory.name) / 'config.json'
        self.config_patch = patch.object(token_app, 'CONFIG', self.config)
        self.config_patch.start()
        self.addCleanup(self.config_patch.stop)

    def write_config(self, value):
        self.config.write_text(json.dumps({'AUTH_TOKEN': value}), encoding='utf-8')

    def test_reads_current_configuration_each_time(self):
        for value in ['test-only-first', 'test-only-second']:
            self.write_config(value)
            obj = handler(token_app.Handler, '/copy', TOKEN_HEADERS)
            obj.do_POST()
            self.assertEqual(obj.result, (200, value))

    def test_invalid_or_missing_configuration_fails_closed(self):
        for value in ['', None, 123, 'x' * 8193]:
            self.write_config(value)
            obj = handler(token_app.Handler, '/copy', TOKEN_HEADERS)
            obj.do_POST()
            self.assertEqual(obj.result[0], 503)
        self.config.unlink()
        obj.do_POST()
        self.assertEqual(obj.result[0], 503)

    def test_helper_rejects_non_admin_cross_site_and_get(self):
        self.write_config('test-only')
        for headers in [[], [('X-Trim-Userid', '1000')],
                        TOKEN_HEADERS + [('Sec-Fetch-Site', 'cross-site')]]:
            obj = handler(token_app.Handler, '/copy', headers)
            obj.do_POST()
            self.assertEqual(obj.result[0], 403)
        obj.do_GET()
        self.assertEqual(obj.result[0], 404)

    def test_sensitive_response_is_not_cacheable(self):
        obj = token_app.Handler.__new__(token_app.Handler)
        obj.wfile = io.BytesIO()
        headers = {}
        obj.send_response = lambda status: None
        obj.send_header = lambda name, value: headers.__setitem__(name, value)
        obj.end_headers = lambda: None
        obj.respond(200, 'test-only')
        self.assertEqual(headers['Cache-Control'], 'no-store')
        self.assertEqual(headers['X-Content-Type-Options'], 'nosniff')


class RepairConfigurationTests(unittest.TestCase):
    def test_refreshes_public_ipv6_origins_and_preserves_other_origins(self):
        # Public IPv6 example used only as data; no network operation occurs.
        original = 'https://localhost:3443,https://[2606:4700:4700::1111]:3443'
        updated = repair.updated_origins(original, ['2001:db8::123'])
        self.assertEqual(updated, 'https://localhost:3443,https://[2001:db8::123]:3443')


if __name__ == '__main__':
    unittest.main()
