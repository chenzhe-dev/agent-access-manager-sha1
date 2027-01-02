import importlib.util
import hashlib
import tarfile
import json
from pathlib import Path
import os
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import build_fpk
import check_deployment
spec=importlib.util.spec_from_file_location('launcher',ROOT/'adapters/fnos/server/launch.py')
launcher=importlib.util.module_from_spec(spec)
spec.loader.exec_module(launcher)

class Packaging(unittest.TestCase):
    def test_staging_is_deterministic_and_excludes_helpers_and_secrets(self):
        with tempfile.TemporaryDirectory() as d:
            a,b=Path(d)/'a',Path(d)/'b'
            one=build_fpk.stage(ROOT,a,'a'*40)
            two=build_fpk.stage(ROOT,b,'a'*40)
            self.assertEqual(one,two)
            self.assertEqual((a/'app/build-info.json').read_bytes(),(b/'app/build-info.json').read_bytes())
            self.assertEqual({p.name for p in (a/'cmd').iterdir()},set(build_fpk.CALLBACKS))
            for p in (a/'cmd').iterdir():
                self.assertEqual(stat.S_IMODE(p.stat().st_mode),0o755)
            self.assertFalse((a/'app/server/token-server.py').exists())
            self.assertFalse((a/'app/server/repair.py').exists())
            self.assertFalse(any(p.suffix in ('.pem','.key','.cer','.log','.pyc') for p in a.rglob('*')))
            self.assertTrue((a/'app/server/device-ui/api.mjs').is_file())
            for name in ('api.mjs','controller.mjs','navigation.mjs','access-model.mjs','style.css'):
                self.assertTrue((a/'app/server/dashboard-ui'/name).is_file())
            self.assertEqual(one['patch_sha256'],build_fpk.PATCH_SHA)

    def test_fpk_structure_validator_rejects_missing_or_nonexec_callback(self):
        import tarfile
        with tempfile.TemporaryDirectory() as d:
            d=Path(d); staged=d/'stage';build_fpk.stage(ROOT,staged,'a'*40)
            with tarfile.open(staged/'app.tgz','w:gz') as tar:
                for path in (staged/'app').iterdir():
                    tar.add(path,arcname=path.name)
            def pack(path):
                manifest=staged/'manifest'
                fields=build_fpk.manifest_fields(manifest.read_bytes())
                fields['checksum']=hashlib.md5((staged/'app.tgz').read_bytes()).hexdigest()
                manifest.write_text(''.join(f'{k:22} = {v}\n' for k,v in fields.items()))
                with tarfile.open(path,'w:gz') as tar:
                    for item in staged.iterdir():
                        if item.name!='app':
                            tar.add(item,arcname=item.name)
            pack(d/'ok.fpk');build_fpk.verify_fpk(d/'ok.fpk')
            (staged/'cmd/install_init').chmod(0o644)
            pack(d/'invalid.fpk')
            with self.assertRaises(ValueError):
                build_fpk.verify_fpk(d/'invalid.fpk')

    def test_version_and_source_commit_validation(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)
            with self.assertRaises(ValueError):
                build_fpk.stage(ROOT,path/'bad','not-sha')
            with self.assertRaises(ValueError):
                build_fpk.stage(ROOT,path/'version','a'*40,'0.1.0; bad')
            self.assertEqual(build_fpk.stage(ROOT,path/'ok','a'*40,'0.1.1')['version'],'0.1.1')

    def test_install_upgrade_generation_rotates_and_upgrade_invalidates(self):
        import subprocess
        with tempfile.TemporaryDirectory() as d:
            dest=Path(d)/'app'
            dest.mkdir()
            (dest/'server/device-ui').mkdir(parents=True)
            for name in ('server/launch.py','server/server.py','server/index.html',
                         'server/device-ui/controller.mjs','build-info.json'):
                (dest/name).write_text('fixture')
            env={**os.environ,'TRIM_APPDEST':str(dest)}
            def callback(name):
                subprocess.run(['/bin/sh',str(ROOT/'adapters/fnos/cmd'/name)],env=env,check=True)
            marker=dest/'.authorization-generation'
            callback('install_callback')
            first=marker.read_text()
            self.assertRegex(first,r'^[0-9a-f]{64}\n$')
            callback('upgrade_init')
            self.assertFalse(marker.exists())
            callback('upgrade_callback')
            self.assertNotEqual(marker.read_text(),first)

    def test_patch_fingerprint_fails_closed(self):
        with tempfile.TemporaryDirectory() as d, patch.object(build_fpk,'PATCH_SHA','0'*64):
            with self.assertRaises(ValueError):
                build_fpk.stage(ROOT,Path(d)/'no','a'*40)

    def test_executable_callbacks_shell_syntax(self):
        import subprocess
        for name in build_fpk.CALLBACKS:
            subprocess.run(['/bin/sh','-n',str(ROOT/'adapters/fnos/cmd'/name)],check=True)

    def test_settings_are_data_not_shell(self):
        self.assertEqual(launcher.parse('AAM_ADMIN_UID=1000\n# comment\nAAM_DEVICE_ADMIN_TEST_WRITES=0\n'),
                         {'AAM_ADMIN_UID':'1000','AAM_DEVICE_ADMIN_TEST_WRITES':'0'})
        for text in ('AAM_ADMIN_UID=$(id)', 'AAM_ADMIN_UID=1\nAAM_ADMIN_UID=2',
                     'AAM_DEVICE_ADMIN_TEST_WRITES=1','AUTH_TOKEN=secret','LD_PRELOAD=/tmp/a'):
            with self.assertRaises(ValueError):
                launcher.parse(text)

    def test_trusted_path_rejects_symlink_and_writable_parent(self):
        # Temporary paths are not root-owned; never claim production owner validation.
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'code'
            path.write_text('x')
            self.assertFalse(check_deployment.check(path))
            (Path(d)/'alias').symlink_to(path)
            self.assertFalse(check_deployment.check(Path(d)/'alias'))

    def test_default_gate_and_root_token_path(self):
        device=(ROOT/'deploy/systemd/codex-mobile-link-device.service').read_text()
        token=(ROOT/'deploy/systemd/codex-mobile-link-token.service').read_text()
        self.assertIn('Environment=AAM_DEVICE_ADMIN_TEST_WRITES=0',device)
        self.assertIn('Environment=AAM_DEVICE_ADMIN_MODE=legacy',device)
        self.assertIn('/usr/local/libexec/agent-access-manager/token-server.py',token)
        self.assertNotIn('@appcenter/codex-mobile-link/server/token-server.py',token)

if __name__=='__main__':
    unittest.main()

class AddressProbe(unittest.TestCase):
    def test_global_ipv6_filtering_and_deduplication(self):
        spec=importlib.util.spec_from_file_location('probe',ROOT/'adapters/fnos/server/linkprobe.py')
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        rows=[{'local':'2606:4700::1','preferred_life_time':100},
              {'local':'2606:4700::1','preferred_life_time':100},
              {'local':'2606:4700::2','preferred_life_time':100,'temporary':True},
              {'local':'2606:4700::3','preferred_life_time':0},
              {'local':'fd00::1','preferred_life_time':100}]
        with patch.object(module.subprocess,'check_output',return_value=json.dumps([{'addr_info':rows}]).encode()):
            self.assertEqual(module.public_addresses(),['2606:4700::1'])
        with patch.dict(os.environ,{'AAM_CA_FILE':'/not-existing-aam-test-ca'}):
            with self.assertRaises(OSError):
                module.tls_context()


class P421Packaging(unittest.TestCase):
    def fake_fnpack(self, stage, target, changes=None, omit_notice=False):
        # Fixture based on observed fnpack 1.3.3 archive shape, not real tool.
        payload=target.with_suffix('.tgz')
        with tarfile.open(payload,'w:gz') as tar:
            for item in sorted((stage/'app').rglob('*')):
                name=item.relative_to(stage/'app').as_posix()
                if item.is_file() and not (omit_notice and name=='NOTICE'):
                    tar.add(item,arcname=name,recursive=False)
        fields=build_fpk.manifest_fields((stage/'manifest').read_bytes())
        fields['checksum']=hashlib.md5(payload.read_bytes()).hexdigest()
        if changes:
            fields.update(changes)
        raw=''.join(f'{k:22} = {v}\n' for k,v in fields.items())
        with tarfile.open(target,'w:gz') as tar:
            import io
            item=tarfile.TarInfo('manifest')
            item.size=len(raw.encode())
            tar.addfile(item,io.BytesIO(raw.encode()))
            tar.add(payload,arcname='app.tgz')
            for item in stage.iterdir():
                if item.name not in ('manifest','app'):
                    tar.add(item,arcname=item.name)
        return raw.encode()

    def test_real_shape_manifest_rewrite_and_license_retention(self):
        with tempfile.TemporaryDirectory() as d:
            d=Path(d);stage=d/'stage'
            info=build_fpk.stage(ROOT,stage,'a'*40)
            self.assertEqual((stage/'app/NOTICE').read_bytes(),(ROOT/'NOTICE').read_bytes())
            self.assertEqual((stage/'app/LICENSE').read_bytes(),(ROOT/'LICENSE').read_bytes())
            self.assertIn('app/NOTICE',info['files'])
            self.assertNotIn('NOTICE',info['files'])
            raw=self.fake_fnpack(stage,d/'ok.fpk')
            final=build_fpk.verify_fpk(d/'ok.fpk',info)
            self.assertEqual(final['manifest_sha256'],hashlib.sha256(raw).hexdigest())
            self.assertNotEqual(final['manifest_sha256'],info['files']['manifest']['sha256'])
            self.fake_fnpack(stage,d/'bad.fpk',omit_notice=True)
            with self.assertRaisesRegex(ValueError,'NOTICE'):
                build_fpk.verify_fpk(d/'bad.fpk',info)
            (stage/'app/NOTICE').write_text('tampered')
            self.fake_fnpack(stage,d/'tampered.fpk')
            with self.assertRaisesRegex(ValueError,'NOTICE'):
                build_fpk.verify_fpk(d/'tampered.fpk',info)

    def test_manifest_semantics_and_checksum_fail_closed(self):
        with tempfile.TemporaryDirectory() as d:
            d=Path(d);stage=d/'stage'
            info=build_fpk.stage(ROOT,stage,'a'*40)
            for key,value in [('appname','evil'),('version','2.0.0'),
                              ('platform','arm'),('desktop_applaunchname','evil.Application'),
                              ('checksum','0'*32),('unknown_field','value')]:
                self.fake_fnpack(stage,d/'bad.fpk',{key:value})
                with self.subTest(key=key),self.assertRaises(ValueError):
                    build_fpk.verify_fpk(d/'bad.fpk',info)
            for raw in (b'appname=x\nappname=y\n',b'appname\n',b'appname=\x00x\n'):
                with self.assertRaises(ValueError):
                    build_fpk.manifest_fields(raw)

    def test_closed_isolated_profile_and_default_gates(self):
        import build_profiles
        with tempfile.TemporaryDirectory() as d:
            d=Path(d);iso=d/'iso';prod=d/'prod'
            one=build_fpk.stage(ROOT,prod,'a'*40)
            two=build_fpk.stage(ROOT,iso,'a'*40,build_profile='isolated-test')
            p=two['build_profile'];self.assertEqual(p['app'],'aam-isolated-test')
            self.assertNotEqual(one['appname'],two['appname'])
            self.assertFalse(p['writes'])
            self.assertIn('aam-isolated-test.Application',(iso/'app/ui/config').read_text())
            self.assertIn('/app/aam-isolated-test',(iso/'app/server/device-ui/api.mjs').read_text())
            dashboard_api=(iso/'app/server/dashboard-ui/api.mjs').read_text()
            self.assertIn('/app/aam-isolated-test',dashboard_api)
            self.assertNotIn('/app/codex-mobile-link',dashboard_api)
            for package in (prod,iso):
                for name in ('host_network.py','network_monitor.py','agent_network.py','network-ui/api.mjs','network-ui/model.mjs','network-ui/view.mjs','certificate_info.py','certificate_service.py','public_ca.py','certificate-ui/api.mjs','certificate-ui/view.mjs','certificate-ui/alerts.mjs','certificate-ui/controller.mjs'):
                    self.assertTrue((package/'app/server'/name).is_file(),name)
            network_api=(iso/'app/server/network-ui/api.mjs').read_text()
            self.assertIn('/app/aam-isolated-test/api/network/v1',network_api)
            self.assertNotIn('/app/codex-mobile-link',network_api)
            certificate_api=(iso/'app/server/certificate-ui/api.mjs').read_text()
            self.assertIn('/app/aam-isolated-test/api/certificates/v1',certificate_api)
            self.assertNotIn('/app/codex-mobile-link',certificate_api)
            self.assertIn('/etc/aam-isolated-test/public-root-ca.cer',(iso/'app/server/public_ca.py').read_text())
            self.assertNotIn('/etc/agent-access-manager/public-root-ca.cer',(iso/'app/server/public_ca.py').read_text())
            self.assertIn("'AAM_FNOS_HTTPS_ORIGIN'",(iso/'app/server/launch.py').read_text())
            self.assertNotIn('/run/codex-mobile-link-',(iso/'app/server/server.py').read_text())
            self.assertIn("env['AAM_DEVICE_ADMIN_TEST_WRITES']='0'",(iso/'app/server/launch.py').read_text())
            self.assertIn('isolated package path alias',(iso/'cmd/main').read_text())
            build_profiles.stage_deployment(ROOT,d/'deployment',p)
            build_profiles.stage_deployment(ROOT,d/'prod-deployment',one['build_profile'])
            self.assertTrue((d/'prod-deployment/helpers/production_gate_config.py').is_file())
            self.assertTrue((d/'prod-deployment/systemd/codex-mobile-link-authorization.timer').is_file())
            self.assertFalse((d/'deployment/helpers/production_gate_config.py').exists())
            self.assertFalse(any('authorization' in item.name for item in (d/'deployment/systemd').iterdir()))
            for package,bundle,mode in ((prod,d/'prod-deployment','production'),
                                         (iso,d/'deployment','isolated-test')):
                policy=package/'app/server/production_gate.py'
                self.assertIn("PROFILE = '"+mode+"'",policy.read_text())
                self.assertEqual(policy.read_bytes(),(bundle/'helpers/production_gate.py').read_bytes())
            unit=(d/'deployment/systemd/aam-isolated-test-device.service').read_text()
            self.assertIn('User=aam-iso-codex',unit)
            self.assertIn('AAM_DEVICE_ADMIN_TEST_WRITES=0',unit)
            self.assertIn('ListenStream=/run/aam-isolated-test-device.sock',
                          (d/'deployment/systemd/aam-isolated-test-device.socket').read_text())
            self.assertIn('/srv/aam-isolated-test/codex-mobile',
                          (d/'deployment/helpers/device-service.py').read_text())
            self.assertNotIn("pwd.getpwnam('codex-mobile-link')",
                             (d/'deployment/helpers/device-service.py').read_text())
            for path in list((iso/'app').rglob('*.py'))+list((d/'deployment').rglob('*.py')):
                compile(path.read_text(),str(path),'exec')
            import subprocess
            for path in (iso/'cmd').iterdir():
                subprocess.run(['/bin/sh','-n',str(path)],check=True)
            self.fake_fnpack(iso,d/'iso.fpk')
            build_fpk.verify_fpk(d/'iso.fpk',two)
            with self.assertRaises(ValueError):
                build_profiles.profile('production/../isolated-test')
            self.assertEqual((ROOT/'adapters/fnos/manifest').read_text(),(prod/'manifest').read_text())

    def test_isolated_lifecycle_rejects_production_and_alias_before_writes(self):
        import subprocess
        with tempfile.TemporaryDirectory() as d:
            d=Path(d);stage=d/'stage'
            build_fpk.stage(ROOT,stage,'a'*40,build_profile='isolated-test')
            prod=d/'codex-mobile-link';prod.mkdir()
            sentinel=prod/'link.pid';sentinel.write_text('unchanged')
            alias=d/'aam-isolated-test';alias.symlink_to(prod,target_is_directory=True)
            for target in (prod,alias):
                env=dict(os.environ,TRIM_APPDEST=str(target),TRIM_PKGVAR=str(target))
                for action in ('start','stop','status'):
                    result=subprocess.run(['/bin/sh',str(stage/'cmd/main'),action],env=env,capture_output=True)
                    self.assertNotEqual(result.returncode,0)
                self.assertEqual(sentinel.read_text(),'unchanged')
                self.assertFalse((prod/'lifecycle.lock').exists())

    def test_isolated_guard_rejects_uid_collision(self):
        import build_profiles
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'guard.py';path.write_text(build_profiles.GUARD)
            spec=importlib.util.spec_from_file_location('iso_guard',path)
            guard=importlib.util.module_from_spec(spec);spec.loader.exec_module(guard)
            from types import SimpleNamespace
            with patch.object(guard.pwd,'getpwnam',return_value=SimpleNamespace(pw_uid=1234)):
                with self.assertRaisesRegex(ValueError,'collision'):
                    guard.identities()
            with patch.object(guard.pwd,'getpwnam',side_effect=lambda name: SimpleNamespace(
                    pw_uid={'aam-isolated-test':1234,'aam-iso-codex':1235,'nas-codex':1235,'codex-mobile-link':1236}[name])):
                with self.assertRaisesRegex(ValueError,'collision'):
                    guard.identities()
