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

from test_device_approval import app, HELPER, HEADERS, REF, REV, RECORD, listing, post, handler, ADMIN, ROUTE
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
        self.intent=root/'intent.json'
        self.settings=root/'settings.env'
        self.status=root/'status.json'
        self.settings.write_text('AAM_DEVICE_ADMIN_TEST_WRITES=0\n')
        (self.appdir/gate.GENERATION).write_text('d'*64+'\n')
        self.mocked(patch.object(gate,'INTENT',self.intent))
        self.mocked(patch.object(gate,'SETTINGS',self.settings))
        self.mocked(patch.object(gate,'STATUS',self.status))
        self.mocked(patch.object(gate,'environment_digest',return_value='e'*64))
        self.cfg={'schema':gate.SCHEMA,'http_enabled':False,'helper_enabled':False,
                  'origin':ORIGIN,'ca_sha256':None,'system_ca_sha256':gate.digest(b'fixture CA'),'source_commit':'a'*40,'version':'1.0.1',
                  'boot_id':'fixture-boot','http_pid':101,'helper_pid':102,
                  'http_start':111,'helper_start':222,'app_dir':str(self.appdir),
                  'build_sha256':gate.file_digest(self.appdir/'build-info.json'),
                  'http_sha256':gate.file_digest(self.appdir/'server/server.py'),
                  'helper_sha256':gate.file_digest(self.helperdir/'device-service.py'),
                  'policy_sha256':gate.file_digest(self.helperdir/'production_gate.py'),
                  'http_uid':1001,'helper_uid':1002,'http_env_sha256':'e'*64,'helper_env_sha256':'e'*64,
                  'settings_sha256':gate.file_digest(self.settings),
                  'generation_sha256':gate.file_digest(self.appdir/gate.GENERATION),'install_inode':self.appdir.stat().st_ino}
        self.install_intent()

        self.write()
        self.start={101:111,102:222}
        self.mocked(patch.object(gate,'AUTHORIZATION',self.path))
        self.mocked(patch.object(gate,'HELPER_DIR',self.helperdir))
        self.mocked(patch.object(gate,'PROFILE','production'))
        self.mocked(patch.object(gate,'system_ca_bytes',return_value=b'fixture CA'))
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

    def install_intent(self):
        value={'schema':gate.INTENT_SCHEMA,'static':{key:self.cfg[key] for key in gate.STATIC_KEYS},
               'approved':{},'blocked':False}
        self.intent.write_bytes(config_tool.encode(value))
        self.cfg['intent_sha256']=gate.digest(self.intent.read_bytes())

    def write(self,http=None,helper=None):
        if http is not None:
            self.cfg['http_enabled']=http
        if helper is not None:
            self.cfg['helper_enabled']=helper
        self.path.write_text(json.dumps(self.cfg))

    def query(self):
        data=listing()
        data['pending'] = [{**RECORD, 'browserType': 'unknown', 'noteKey': None}]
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
        (self.helperdir/'production_gate_config.py').write_text('fixture worker')
        info = {**self.info, 'upstream_commit':config_tool.UPSTREAM,'patch_sha256':config_tool.PATCH,'files': {
            'app/server/'+name: {'sha256':gate.file_digest(self.appdir/'server'/name)}
            for name in ('server.py','launch.py','production_gate.py')}}
        (self.appdir/'build-info.json').write_text(json.dumps(info))
        reviewed = self.appdir.parent/'reviewed.json'
        approved = {**info, 'deployment_files': {
            'helpers/'+name:gate.file_digest(self.helperdir/name)
            for name in ('device-service.py','device-query.mjs','production_gate.py','production_gate_config.py')}}
        reviewed.write_text(json.dumps(approved))
        args=types.SimpleNamespace(origin=ORIGIN,app_dir=self.appdir,
                approved_build_info=reviewed,http_pid=101,helper_pid=102,
                http=False,helper=False,use_ca=False)
        before=self.path.read_bytes()
        with patch.object(config_tool,'process_command'), patch.object(config_tool,'process_environment',
                return_value={'AAM_DEVICE_ADMIN_TEST_WRITES':'0','AAM_DEVICE_ADMIN_MODE':'patched'}):
            candidate=config_tool.make_candidate(args)
            self.assertFalse(gate.both_enabled(candidate))
            args.http=args.helper=True
            candidate=config_tool.make_candidate(args)
            self.assertTrue(gate.both_enabled(candidate))
            self.assertEqual(self.path.read_bytes(),before)
            self.cfg=candidate
            self.install_intent()
            self.write()
            self.assertEqual(gate.read_config(),candidate)
            (self.helperdir/'device-query.mjs').write_text('changed')
            with self.assertRaises(ValueError):
                config_tool.make_candidate(args)

    def test_intent_removal_and_generation_change_reject_both_gates(self):
        self.write(True,True)
        self.assertTrue(self.http_call({'action':'list'})['capabilities']['approve'])
        backup=self.intent.read_bytes()
        self.intent.unlink()
        self.assertEqual(self.http_call(REQUEST)['error'],'mutation_disabled')
        self.assertEqual(self.helper_call(REQUEST)['error'],'mutation_disabled')
        self.intent.write_bytes(backup)
        (self.appdir/gate.GENERATION).write_text('f'*64+'\n')
        self.assertEqual(self.http_call(REQUEST)['error'],'mutation_disabled')
        self.assertEqual(self.helper_call(REQUEST)['error'],'mutation_disabled')
        self.upstream.assert_not_called()

    def test_settings_and_environment_change_reject_runtime(self):
        self.write(True,True)
        with patch.object(gate,'environment_digest',return_value='f'*64):
            self.assertEqual(self.http_call(REQUEST)['error'],'mutation_disabled')
            self.assertEqual(self.helper_call(REQUEST)['error'],'mutation_disabled')
        self.settings.write_text('changed')
        self.assertEqual(self.http_call(REQUEST)['error'],'mutation_disabled')
        self.assertEqual(self.helper_call(REQUEST)['error'],'mutation_disabled')

    def recovery_fixture(self):
        # Real temporary atomic-files and lock implementation, fake service discovery/TLS.
        # Never operates on fixed production paths or a real systemd unit.
        import types
        self.mocked(patch.object(config_tool,'trusted_directory'))
        self.mocked(patch.object(config_tool,'discover',return_value=(101,102)))
        self.ready=self.mocked(patch.object(config_tool,'live_ready',return_value=True))
        self.approved=self.path.parent/'approved.json'
        self.approved.write_text('{}')
        self.mocked(patch.object(config_tool,'make_candidate',side_effect=lambda args,approved:
            {**self.cfg,'http_enabled':True,'helper_enabled':True,'boot_id':gate.boot_id(),
             'http_pid':args.http_pid,'helper_pid':args.helper_pid,
             'http_start':self.start[args.http_pid],'helper_start':self.start[args.helper_pid],
             'intent_sha256':None}))
        return types.SimpleNamespace(origin=ORIGIN,app_dir=self.appdir,use_ca=False,approved_build_info=self.approved)

    def test_recovery_first_install_restart_and_boot_rebind(self):
        args=self.recovery_fixture()
        config_tool.revoke()
        self.assertEqual(config_tool.recover(),'disabled')
        self.assertFalse(self.path.exists())
        self.assertEqual(config_tool.enable(args),'enabled')
        before=gate.read_config()
        self.start[101]+=100; self.start[102]+=100
        with patch.object(gate,'boot_id',return_value='fixture-next-boot'):
            with self.assertRaises(ValueError): gate.read_config()
            self.assertEqual(config_tool.recover(),'enabled')
            after=gate.read_config()
            self.assertNotEqual(before['boot_id'],after['boot_id'])
            self.assertNotEqual(before['http_start'],after['http_start'])
            self.assertNotEqual(before['helper_start'],after['helper_start'])
            self.assertEqual(before['intent_sha256'],after['intent_sha256'])
        self.upstream.assert_not_called()

    def test_recovery_disable_sticky_and_malformed_intent(self):
        args=self.recovery_fixture()
        config_tool.enable(args)
        config_tool.revoke()
        self.assertEqual(config_tool.recover(),'disabled')
        self.assertFalse(self.path.exists())
        self.assertFalse(self.intent.exists())
        self.assertEqual(self.http_call(REQUEST)['error'],'mutation_disabled')
        self.intent.write_text('{"schema":"invalid"}')
        self.assertEqual(config_tool.recover(),'needs_reauthorization')
        self.assertFalse(self.path.exists())

    def test_recovery_start_order_and_probe_failure_are_retryable_readonly(self):
        args=self.recovery_fixture()
        config_tool.enable(args)
        self.start[102]+=1
        with patch.object(config_tool,'discover',side_effect=RuntimeError('not ready')):
            self.assertEqual(config_tool.recover(),'error')
            self.assertFalse(self.path.exists())
            self.assertTrue(self.intent.exists())
        self.ready.return_value=False
        self.assertEqual(config_tool.recover(),'error')
        self.assertFalse(self.path.exists())
        self.ready.return_value=True
        self.assertEqual(config_tool.recover(),'enabled')
        self.upstream.assert_not_called()

    def test_recovery_mismatch_blocks_even_if_original_fingerprint_returns(self):
        args=self.recovery_fixture()
        config_tool.enable(args)
        old=self.cfg['settings_sha256']
        self.cfg['settings_sha256']='9'*64
        self.assertEqual(config_tool.recover(),'needs_reauthorization')
        self.assertTrue(gate.read_intent()[0]['blocked'])
        self.assertFalse(self.path.exists())
        self.cfg['settings_sha256']=old
        self.assertEqual(config_tool.recover(),'needs_reauthorization')
        self.assertFalse(self.path.exists())
        self.assertEqual(config_tool.enable(args),'enabled')

    def test_recovery_ca_change_and_bad_permission_fail_closed(self):
        args=self.recovery_fixture()
        config_tool.enable(args)
        with patch.object(gate,'system_ca_bytes',return_value=b'changed CA'):
            self.assertEqual(config_tool.recover(),'needs_reauthorization')
            self.assertFalse(self.path.exists())
        self.assertEqual(config_tool.enable(args),'enabled')
        original=gate.trusted_bytes.side_effect
        def deny_intent(path,*args):
            if path==self.intent:raise PermissionError('bad owner')
            return original(path,*args)
        with patch.object(gate,'trusted_bytes',side_effect=deny_intent):
            self.assertEqual(config_tool.recover(),'needs_reauthorization')
            self.assertFalse(self.path.exists())

    def test_disable_serialized_against_recovery_in_progress(self):
        import threading, time, types
        args=self.recovery_fixture()
        config_tool.enable(args)
        self.start[101]+=1
        waiting=threading.Event(); proceed=threading.Event(); closed=threading.Event()
        results=[]
        original=os.fstat
        def owner(fd):
            st=original(fd)
            return types.SimpleNamespace(st_uid=0,st_mode=st.st_mode,st_nlink=st.st_nlink,st_size=st.st_size)
        def slow_ready(writable=False):
            if not writable and not waiting.is_set():
                waiting.set()
                if not proceed.wait(3):raise RuntimeError('test timed out')
            return True
        self.ready.side_effect=slow_ready
        def restore():
            with config_tool.locked(): results.append(config_tool.recover())
        def close():
            with config_tool.locked(): results.append(config_tool.revoke())
            closed.set()
        with patch.object(config_tool.os,'geteuid',return_value=0),patch.object(config_tool.os,'fstat',side_effect=owner):
            a=threading.Thread(target=restore); b=threading.Thread(target=close)
            a.start(); self.assertTrue(waiting.wait(3)); b.start()
            self.assertFalse(closed.wait(.05))
            proceed.set(); a.join(3); b.join(3)
            self.assertFalse(a.is_alive() or b.is_alive())
        self.assertEqual(results,['enabled','disabled'])
        self.assertFalse(self.intent.exists())
        self.assertFalse(self.path.exists())
        self.assertEqual(config_tool.recover(),'disabled')

    def test_status_codes_and_capabilities_are_redacted_even_on_failure(self):
        self.write(True,True)
        with patch.object(app,'device_request',return_value={**listing(),'mode':'live','push':'confirmed','capabilities':HELPER.LIVE_CAPABILITIES}):
            obj=handler(app.Handler,ROUTE+'/capabilities',ADMIN)
            obj.do_GET()
            result=json.loads(obj.result[1])
            self.assertEqual(result['authorization'],'enabled')
            self.assertNotIn('origin',result)
            self.assertNotIn('intent_sha256',result)
        config_tool_state={'state':'checking','intent_sha256':self.cfg['intent_sha256'],
                           'boot':gate.boot_id(),'at':config_tool.time.monotonic()}
        self.status.write_bytes(config_tool.encode(config_tool_state))
        with patch.object(app,'device_request',return_value=app.device_error('state_unavailable')):
            obj=handler(app.Handler,ROUTE+'/capabilities',ADMIN)
            obj.do_GET()
            self.assertEqual(obj.result[0],503)
            self.assertEqual(json.loads(obj.result[1])['authorization'],'checking')
            self.assertNotIn('pending',json.loads(obj.result[1]))
        config_tool_state['at']-=120
        self.status.write_bytes(config_tool.encode(config_tool_state))
        self.assertEqual(gate.authorization_status(), 'error')
        self.intent.unlink()
        self.assertEqual(gate.authorization_status(), 'disabled')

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
        with patch.object(gate,'system_ca_bytes',return_value=b'fixture CA'), \
                patch.object(gate.ssl,'create_default_context',return_value=context) as create, \
                patch.object(gate.socket,'create_connection',return_value=raw):
            raw.__enter__=Mock(return_value=raw);raw.__exit__=Mock(return_value=False)
            wrapped=Mock();wrapped.__enter__=Mock(return_value=wrapped);wrapped.__exit__=Mock(return_value=False)
            context.wrap_socket.return_value=wrapped
            cfg={'origin':'https://[2001:db8::1]:5667','ca_sha256':None,'system_ca_sha256':gate.digest(b'fixture CA')}
            self.assertTrue(gate.tls_valid(cfg))
            create.assert_called_once_with(cadata='fixture CA')
            context.wrap_socket.assert_called_once_with(raw,server_hostname='2001:db8::1')
            context.wrap_socket.side_effect=gate.ssl.SSLCertVerificationError('invalid certificate')
            self.assertFalse(gate.tls_valid(cfg))
