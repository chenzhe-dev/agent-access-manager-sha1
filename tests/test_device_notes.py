"""Device metadata is not authorization. Synthetic file and HTTP boundaries."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from test_device_approval import app, HELPER, REF, REV, RECORD, listing, post, handler, ADMIN, HEADERS, ROUTE, ORIGIN

KEY = 'd' * 64
NOTES = app.device_notes


def snapshot():
    return {**listing(), 'mode': 'live', 'push': 'confirmed', 'pending': [],
            'authorized': [{**RECORD, 'requestedAt': None, 'approvedAt': 123,
                            'browserType': 'edge', 'noteKey': KEY}],
            'capabilities': HELPER.LIVE_CAPABILITIES.copy()}


class DeviceNotes(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'device-notes.json'
        env = patch.dict(os.environ, {'TRIM_PKGVAR': tmp.name, 'AAM_DEVICE_ADMIN_ORIGIN': ORIGIN,
                                     'AAM_DEVICE_ADMIN_TEST_WRITES': '1'})
        env.start()
        self.addCleanup(env.stop)
        profile = patch.object(app.production_gate, 'PROFILE', 'isolated-test')
        profile.start()
        self.addCleanup(profile.stop)

    def test_persist_edit_clear_and_new_grant_isolation(self):
        NOTES.update(KEY, '家用电脑')
        self.assertEqual(NOTES.load(self.path), {KEY: '家用电脑'})
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(NOTES.enrich(snapshot())['authorized'][0]['note'], '家用电脑')
        NOTES.update(KEY, '<img src=x>')
        row = NOTES.enrich(snapshot())['authorized'][0]
        self.assertEqual(row['note'], '<img src=x>')
        self.assertNotIn('noteKey', row)
        changed = snapshot()
        changed['authorized'][0]['noteKey'] = 'e'*64
        self.assertEqual(NOTES.enrich(changed)['authorized'][0]['note'], '')
        NOTES.update(KEY, '')
        self.assertEqual(NOTES.load(self.path), {})

    def test_invalid_or_unsafe_store_not_overwritten_or_leaked(self):
        for bad in ['a'*65, '\x00', '\u202e', '\ud800', 3]:
            with self.assertRaises(ValueError):
                NOTES.update(KEY, bad)
        self.path.write_text('{bad')
        self.path.chmod(0o600)
        with self.assertRaises(ValueError):
            NOTES.update(KEY, 'test')
        result = NOTES.enrich(snapshot())
        self.assertFalse(result['notesAvailable'])
        self.assertFalse(result['authorized'][0]['noteEditable'])
        self.assertNotIn('noteKey', result['authorized'][0])
        self.assertEqual(self.path.read_text(), '{bad')
        self.path.unlink()
        target = self.path.with_name('other')
        target.write_text('unchanged')
        self.path.symlink_to(target)
        with self.assertRaises(OSError):
            NOTES.update(KEY, 'test')
        self.assertEqual(target.read_text(), 'unchanged')

    def send(self, value='办公电脑', headers=HEADERS, revision=REV):
        body = json.dumps({'ref': REF, 'revision': revision, 'note': value}).encode()
        obj = post(headers=headers, body=body, action='note')
        obj.do_POST()
        return obj.result

    def test_admin_csrf_revision_gate_and_only_local_metadata(self):
        with patch.object(app, 'device_request', return_value=snapshot()) as call:
            self.assertEqual(self.send(headers=HEADERS[2:])[0], 403)
            self.assertEqual(self.send(headers=[h for h in HEADERS if h[0]!='Origin'])[0], 403)
            self.assertEqual(self.send(value='a'*65)[0], 400)
            call.assert_not_called()
            self.assertEqual(self.send(revision='f'*64)[0], 409)
            self.assertFalse(self.path.exists())
            with patch.dict(os.environ, {'AAM_DEVICE_ADMIN_TEST_WRITES':'0'}):
                self.assertEqual(self.send()[0], 503)
            self.assertEqual(self.send()[0], 200)
            self.assertEqual(NOTES.load(self.path), {KEY:'办公电脑'})
            self.assertTrue(all(c.args == ({'action':'list'},) for c in call.call_args_list))
            self.assertEqual(self.send('')[0], 200)
            self.assertEqual(NOTES.load(self.path), {})

    def test_missing_generation_or_revoke_does_not_update(self):
        for state in (listing(), {**snapshot(), 'mode':'legacy'}):
            with patch.object(app, 'device_request', return_value=state):
                self.assertIn(self.send()[0], (409,503))
        state = snapshot()
        state['authorized'][0]['noteKey'] = None
        with patch.object(app, 'device_request', return_value=state):
            self.assertEqual(self.send()[0], 503)
        self.assertFalse(self.path.exists())

    def test_get_never_returns_internal_key(self):
        NOTES.update(KEY, '设备')
        with patch.object(app, 'device_request', return_value=snapshot()):
            obj=handler(app.Handler, ROUTE+'/devices', ADMIN)
            obj.do_GET()
        body=json.loads(obj.result[1])
        self.assertEqual(body['authorized'][0]['note'], '设备')
        self.assertNotIn(KEY, obj.result[1].decode())
        self.assertNotIn('noteKey', obj.result[1].decode())

    def test_invalid_protocol_rows(self):
        for value in ('bad', 42):
            state=snapshot()
            state['authorized'][0]['noteKey']=value
            self.assertFalse(HELPER.valid_rows(state, live=True))
        self.assertTrue(HELPER.valid_rows(snapshot(), live=True))
        state=snapshot()
        state['authorized'][0]['browserType']='raw UA'
        self.assertFalse(HELPER.valid_rows(state, live=True))

    def test_duplicate_private_key_fails_closed(self):
        state=snapshot()
        state['authorized'].append({**state['authorized'][0], 'ref':'f'*64})
        self.assertFalse(HELPER.valid_rows(state, live=True))
