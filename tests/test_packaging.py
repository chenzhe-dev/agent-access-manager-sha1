import importlib.util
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
            self.assertEqual(one['patch_sha256'],build_fpk.PATCH_SHA)

    def test_fpk_structure_validator_rejects_missing_or_nonexec_callback(self):
        import tarfile
        with tempfile.TemporaryDirectory() as d:
            d=Path(d); staged=d/'stage';build_fpk.stage(ROOT,staged,'a'*40)
            with tarfile.open(staged/'app.tgz','w:gz') as tar:
                for path in (staged/'app').iterdir():
                    tar.add(path,arcname=path.name)
            def pack(path):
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
