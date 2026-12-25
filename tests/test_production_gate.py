"""Production-mode authorization with isolated paths, UID/PID and upstream fixtures."""
import copy
import errno
import hashlib
import io
import json
import os
from pathlib import Path
import stat
import tempfile
import types
import unittest
from unittest.mock import Mock, patch

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import production_gate_config as config_tool

from test_device_approval import app, HELPER, HEADERS, REF, REV, RECORD, listing, post
import production_gate as gate

ORIGIN='https://nas.example.invalid:5443'
REQUEST={'action':'approve','ref':REF,'revision':REV}
SUCCESS={'ok':True,'outcome':'success','persistence':'confirmed',
         'runtime':'confirmed','push':'not_applicable'}


class ProductionGateTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root=Path(folder.name)
        self.appdir=root/'@appcenter/codex-mobile-link'
        (self.appdir/'server').mkdir(parents=True)
        self.helperdir=root/'helper'
        self.helperdir.mkdir()
        for target,source in ((self.appdir/'server/server.py',Path(app.__file__)),
                              (self.helperdir/'device-service.py',Path(HELPER.__file__)),
                              (self.appdir/'server/production_gate.py',Path(gate.__file__)),
                              (self.helperdir/'production_gate.py',Path(gate.__file__))):
            target.write_bytes(source.read_bytes())
        self.info={'source_commit':'a'*40,'version':'1.0.1','appname':'codex-mobile-link',
                   'build_profile':{'profile':'production'}}
        (self.appdir/'build-info.json').write_text(json.dumps(self.info))
        self.path=root/'authorization.json'
        self.cfg={'schema':gate.SCHEMA,'http_enabled':False,'helper_enabled':False,
                  'origin':ORIGIN,'ca_sha256':None,'source_commit':'a'*40,'version':'1.0.1',
                  'boot_id':'fixture-boot','http_pid':101,'helper_pid':102,
                  'http_start':111,'helper_start':222,'app_dir':str(self.appdir),
                  'build_sha256':gate.file_digest(self.appdir/'build-info.json'),
                  'http_sha256':gate.file_digest(self.appdir/'server/server.py'),
                  'helper_sha256':gate.file_digest(self.helperdir/'device-service.py'),
                  'policy_sha256':gate.file_digest(self.helperdir/'production_gate.py')}
        self.write()
        self.start={101:111,102:222}
        self.mocked(patch.object(gate,'AUTHORIZATION',self.path))
        self.mocked(patch.object(gate,'HELPER_DIR',self.helperdir))
        self.mocked(patch.object(gate,'PROFILE','production'))
        self.mocked(patch.object(gate,'trusted_bytes',side_effect=lambda path,*a: Path(path).read_bytes()))
        self.mocked(patch.object(gate,'boot_id',return_value='fixture-boot'))
        self.mocked(patch.object(gate,'identities',return_value=(1001,1002)))
        self.mocked(patch.object(gate,'process_start',side_effect=lambda pid,uid:self.start[pid]))
        self.mocked(patch.object(app,'__file__',str(self.appdir/'server/server.py')))
        self.mocked(patch.object(HELPER,'__file__',str(self.helperdir/'device-service.py')))
        self.mocked(patch.dict(os.environ,{'AAM_DEVICE_ADMIN_MODE':'patched','AAM_DEVICE_ADMIN_TEST_WRITES':'0',
                                         'AAM_ADMIN_UID':'1000','AAM_DEVICE_ADMIN_ORIGIN':ORIGIN}))
        self.tls=self.mocked(patch.object(gate,'tls_valid',return_value=True))
        self.upstream=self.mocked(patch.object(HELPER,'live_request',return_value=SUCCESS))
        self.mocked(patch.object(HELPER,'current_query',side_effect=self.query))
        self.conn=Mock()
        self.conn.__enter__=Mock(return_value=self.conn)
        self.conn.__exit__=Mock(return_value=False)
        self.conn.sendall.side_effect=self.send
        self.mocked(patch.object(app.socket,'socket',return_value=self.conn))

    def mocked(self,patcher):
        result=patcher.start()
        self.addCleanup(patcher.stop)
        return result

    def write(self,http=None,helper=None):
        if http is not None:
            self.cfg['http_enabled']=http
        if helper is not None:
            self.cfg['helper_enabled']=helper
        self.path.write_text(json.dumps(self.cfg))

    def query(self):
        data=listing()
        data.update(mode='live',push='confirmed',
                    capabilities=(HELPER.LIVE_CAPABILITIES if HELPER.write_gate() else HELPER.CAPABILITIES))
        return data

    def helper_call(self,req,peer=101):
        with patch.object(gate.os,'getuid',return_value=1002), patch.object(gate.os,'getpid',return_value=102):
            return HELPER.dispatch(req,peer_pid=peer)

    def send(self,raw):
        result=self.helper_call(json.loads(raw))
        self.conn.makefile.return_value=io.BytesIO(json.dumps(result).encode()+b'\n')

    def http_call(self,req):
        with patch.object(gate.os,'getuid',return_value=1001), patch.object(gate.os,'getpid',return_value=101):
            return app.device_request(req,origin=ORIGIN)

    def http_post(self,headers=HEADERS):
        with patch.object(gate.os,'getuid',return_value=1001), patch.object(gate.os,'getpid',return_value=101):
            obj=post(headers);obj.do_POST();return obj.result

    def test_default_and_single_gates_both_fail_closed(self):
        for http,helper in [(False,False),(True,False),(False,True)]:
            with self.subTest(http=http,helper=helper):
                self.write(http,helper)
                self.assertFalse(self.http_call({'action':'list'})['capabilities']['approve'])
                self.assertEqual(self.http_call(REQUEST)['error'],'mutation_disabled')
                self.assertEqual(self.helper_call(REQUEST)['error'],'mutation_disabled')
                self.upstream.assert_not_called()

    def test_both_gates_allow_exact_request_and_close_without_restart(self):
        self.write(True,True)
        self.assertTrue(self.http_call({'action':'list'})['capabilities']['approve'])
        result=self.http_post()
        self.assertEqual(result[0],200)
        self.upstream.assert_called_once_with(REQUEST,peer_pid=101)
        self.upstream.reset_mock()
        self.path.unlink()
        self.assertFalse(self.http_call({'action':'list'})['capabilities']['approve'])
        self.assertEqual(self.http_call(REQUEST)['error'],'mutation_disabled')
        self.assertEqual(self.helper_call(REQUEST)['error'],'mutation_disabled')
        self.upstream.assert_not_called()

    def test_wrong_uid_or_origin_and_csrf_headers_rejected(self):
        self.write(True,True)
        for headers in (HEADERS[2:], HEADERS+[('Origin',ORIGIN)],
                        [(k,'https://other.invalid' if k=='Origin' else v) for k,v in HEADERS],
                        [(k,'cross-site' if k=='Sec-Fetch-Site' else v) for k,v in HEADERS]):
            self.assertEqual(self.http_post(headers)[0],403)
        self.assertEqual(self.helper_call(REQUEST,peer=999)['error'],'mutation_disabled')
        with patch.object(gate.os,'getuid',return_value=999),patch.object(gate.os,'getpid',return_value=101):
            self.assertIsNone(app.production_http_config())
        self.upstream.assert_not_called()

    def test_invalid_config_and_version_or_process_change(self):
        self.write(True,True)
        original=copy.deepcopy(self.cfg)
        for key,value in [('http_enabled','1'),('origin','http://nas.example.invalid'),
                          ('source_commit','c'*40),('version','2.0.0'),('http_sha256','0'*64),
                          ('helper_sha256','0'*64),('policy_sha256','0'*64),('boot_id','old')]:
            with self.subTest(key=key):
                self.cfg={**original,key:value};self.write()
                self.assertEqual(self.http_call(REQUEST)['error'],'mutation_disabled')
                self.assertEqual(self.helper_call(REQUEST)['error'],'mutation_disabled')
        self.cfg=original;self.write()
        self.start[101]+=1
        self.assertEqual(self.http_call(REQUEST)['error'],'mutation_disabled')
        self.assertEqual(self.helper_call(REQUEST)['error'],'mutation_disabled')
        self.start[101]-=1
        self.start[102]+=1
        self.assertEqual(self.http_call(REQUEST)['error'],'mutation_disabled')
        self.assertEqual(self.helper_call(REQUEST)['error'],'mutation_disabled')
        self.upstream.assert_not_called()

    def test_production_test_env_cannot_enable(self):
        with patch.dict(os.environ,{'AAM_DEVICE_ADMIN_TEST_WRITES':'1'}):
            self.assertEqual(self.http_call(REQUEST)['error'],'mutation_disabled')
            self.assertEqual(self.helper_call(REQUEST)['error'],'mutation_disabled')
        self.upstream.assert_not_called()
        with patch.object(gate,'PROFILE','isolated-test'),patch.dict(os.environ,{'AAM_DEVICE_ADMIN_TEST_WRITES':'1'}):
            self.assertTrue(app.http_write_gate())
            self.assertTrue(HELPER.write_gate())
        with patch.object(gate,'PROFILE','isolated-test'):
            self.write(True,True)
            self.assertFalse(app.http_write_gate())
            self.assertFalse(HELPER.write_gate())

    def test_tls_invalid_and_origin_changed_during_check(self):
        self.write(True,True)
        self.tls.return_value=False
        self.assertFalse(self.http_call({'action':'list'})['capabilities']['approve'])
        self.assertEqual(self.http_call(REQUEST)['error'],'mutation_disabled')
        self.tls.return_value=True
        self.tls.side_effect=lambda cfg: (self.write(False,True) or True)
        self.assertEqual(self.http_call(REQUEST)['error'],'mutation_disabled')
        self.upstream.assert_not_called()

    def test_stale_revision_still_fails(self):
        self.write(True,True)
        self.assertEqual(self.helper_call({**REQUEST,'revision':'c'*64})['error'],'state_conflict')
        self.upstream.assert_not_called()

    def test_prepare_candidate_only_and_reviewed_fingerprints(self):
        for name in ('launch.py',):
            (self.appdir/'server'/name).write_text('fixture launcher')
        (self.helperdir/'device-query.mjs').write_text('fixture query')
        info = {**self.info, 'files': {
            'app/server/'+name: {'sha256':gate.file_digest(self.appdir/'server'/name)}
            for name in ('server.py','launch.py','production_gate.py')}}
        (self.appdir/'build-info.json').write_text(json.dumps(info))
        reviewed = self.appdir.parent/'reviewed.json'
        approved = {**info, 'deployment_files': {
            'helpers/'+name:gate.file_digest(self.helperdir/name)
            for name in ('device-service.py','device-query.mjs','production_gate.py')}}
        reviewed.write_text(json.dumps(approved))
        args=types.SimpleNamespace(origin=ORIGIN,app_dir=self.appdir,
                approved_build_info=reviewed,http_pid=101,helper_pid=102,
                http=False,helper=False,use_ca=False)
        before=self.path.read_bytes()
        original=Path.read_bytes
        def read_cmd(path):
            if str(path)=='/proc/101/cmdline':
                return b'python3\0'+os.fsencode(self.appdir/'server/server.py')+b'\0'
            if str(path)=='/proc/102/cmdline':
                return b'python3\0'+os.fsencode(self.helperdir/'device-service.py')+b'\0'
            return original(path)
        with patch.object(Path,'read_bytes',read_cmd):
            candidate=config_tool.make_candidate(args)
            self.assertFalse(gate.both_enabled(candidate))
            args.http=args.helper=True
            candidate=config_tool.make_candidate(args)
            self.assertTrue(gate.both_enabled(candidate))
            self.assertEqual(self.path.read_bytes(),before)
            self.path.write_text(json.dumps(candidate))
            self.assertEqual(gate.read_config(),candidate)
            (self.helperdir/'device-query.mjs').write_text('changed')
            with self.assertRaises(ValueError):
                config_tool.make_candidate(args)

    def test_invalid_loader_or_permission_fails_closed(self):
        self.write(True,True)
        for error in (PermissionError('unsafe config'),ValueError('bad mode'),FileNotFoundError()):
            with patch.object(gate,'trusted_bytes',side_effect=error):
                self.assertEqual(self.http_call(REQUEST)['error'],'mutation_disabled')
                self.assertEqual(self.helper_call(REQUEST)['error'],'mutation_disabled')
        self.path.write_text('{"schema":"one","schema":"two"}')
        self.assertEqual(self.http_call(REQUEST)['error'],'mutation_disabled')
        self.upstream.assert_not_called()


class ConfigChecks(unittest.TestCase):
    def test_precise_https_origin(self):
        for valid in ('https://nas.example.invalid','https://nas.example.invalid:5667',
                      'https://[2001:db8::1]:5667','https://192.0.2.1:5667'):
            gate.precise_origin(valid)
        for invalid in ('http://nas.example.invalid','https://*.example.invalid','https://nas.example.invalid/',
                        'https://nas.example.invalid:443','https://nas.example.invalid:0',
                        'https://user@nas.example.invalid','https://nas.example.invalid?x=1',
                        'https://[fe80::1%25eth0]','https://nas.example.invalid#x','https://NAS.example.invalid',
                        'https://nas.example.invalid\n'):
            with self.subTest(invalid=invalid),self.assertRaises(ValueError):
                gate.precise_origin(invalid)

    def test_trusted_reader_rejects_writable_parent_and_alias(self):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/'gate';f.write_text('{}')
            # /tmp or the temporary parent is not a trusted root-owned chain.
            with self.assertRaises((ValueError,OSError)):
                gate.trusted_bytes(f)
            link=Path(d)/'link';link.symlink_to(f)
            # Simulate root-owned directories only; actual O_NOFOLLOW still rejects link.
            original=os.fstat
            def mocked(fd):
                info=original(fd)
                return types.SimpleNamespace(st_uid=0,st_mode=info.st_mode & ~0o022,
                                             st_nlink=info.st_nlink,st_size=info.st_size)
            with patch.object(gate.os,'fstat',side_effect=mocked):
                self.assertEqual(gate.trusted_bytes(f),b'{}')
                with self.assertRaises(OSError):
                    gate.trusted_bytes(link)

    def test_tls_uses_normal_cert_verification(self):
        context=Mock()
        raw=Mock()
        with patch.object(gate.ssl,'create_default_context',return_value=context) as create, \
                patch.object(gate.socket,'create_connection',return_value=raw):
            raw.__enter__=Mock(return_value=raw);raw.__exit__=Mock(return_value=False)
            wrapped=Mock();wrapped.__enter__=Mock(return_value=wrapped);wrapped.__exit__=Mock(return_value=False)
            context.wrap_socket.return_value=wrapped
            cfg={'origin':'https://[2001:db8::1]:5667','ca_sha256':None}
            self.assertTrue(gate.tls_valid(cfg))
            create.assert_called_once_with(cadata=None)
            context.wrap_socket.assert_called_once_with(raw,server_hostname='2001:db8::1')
            context.wrap_socket.side_effect=gate.ssl.SSLCertVerificationError('invalid certificate')
            self.assertFalse(gate.tls_valid(cfg))
