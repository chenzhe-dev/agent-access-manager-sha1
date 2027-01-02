"""Read-only installed-path/ownership check; never starts services or reads secrets."""
import argparse
import hashlib
import os
import pwd
import grp
import json
from pathlib import Path
import stat

HELPERS = (
    '/usr/local/libexec/agent-access-manager/device-service.py',
    '/usr/local/libexec/agent-access-manager/device-query.mjs',
    '/usr/local/libexec/agent-access-manager/token-server.py',
    '/usr/local/libexec/agent-access-manager/production_gate.py',
)
RECOVERY = ('/usr/local/libexec/agent-access-manager/production_gate_config.py',)
RECOVERY_UNITS = tuple('/etc/systemd/system/codex-mobile-link-authorization.'+suffix for suffix in ('service','timer'))
REPAIR = ('/usr/local/libexec/codex-mobile-link/repair.py',
          '/usr/local/libexec/codex-mobile-link/linkprobe.py')
UNITS = tuple('/etc/systemd/system/codex-mobile-link-'+name+'.'+suffix
              for name in ('device','token') for suffix in ('service','socket'))
REPAIR_UNITS = tuple('/etc/systemd/system/codex-mobile-link-repair.'+suffix for suffix in ('service','socket'))

def check(path, owner=0):
    if not path.is_absolute():
        return False
    try:
        for part in [path,*path.parents]:
            s=part.lstat()
            if s.st_uid!=owner or s.st_mode & 0o022 or not (stat.S_ISREG(s.st_mode) if part==path else stat.S_ISDIR(s.st_mode)):
                return False
        return True
    except OSError:
        return False

ROOT=Path(__file__).resolve().parents[1]
EXPECTED = {
    HELPERS[0]:'adapters/fnos/device/device-service.py',
    HELPERS[1]:'adapters/fnos/device/device-query.mjs',
    HELPERS[2]:'adapters/fnos/server/token-server.py',
    HELPERS[3]:'adapters/fnos/server/production_gate.py',
    REPAIR[0]:'adapters/fnos/repair/repair.py',
    REPAIR[1]:'adapters/fnos/server/linkprobe.py',
    RECOVERY[0]:'tools/production_gate_config.py',
    **{name:'deploy/systemd/'+Path(name).name for name in UNITS+REPAIR_UNITS+RECOVERY_UNITS},
}

def same_bytes(path, source):
    try:
        return hashlib.sha256(path.read_bytes()).digest()==hashlib.sha256(source.read_bytes()).digest()
    except OSError:
        return False

def check_isolated(bundle):
    """Read-only comparison of generated bundle with intended isolated install."""
    from build_profiles import profile
    p=profile('isolated-test')
    try:
        if json.loads((bundle/'profile.json').read_text()) != p:
            raise ValueError('bundle profile mismatch')
        app=pwd.getpwnam(p['app']).pw_uid
        service=pwd.getpwnam(p['account']).pw_uid
        group=grp.getgrnam(p['package_group']).gr_gid
        forbidden={0}
        for name in ('codex-mobile-link','nas-codex'):
            try:
                forbidden.add(pwd.getpwnam(name).pw_uid)
            except KeyError:
                pass
        if app==service or app in forbidden or service in forbidden or group==0:
            raise ValueError('isolated account collision')
        for name in ('codex-mobile-link','nas-codex'):
            try:
                if group==grp.getgrnam(name).gr_gid:
                    raise ValueError('isolated group collision')
            except KeyError:
                pass
        expected={}
        for name in ('device-service.py','device-query.mjs','token-server.py','production_gate.py','isolation_guard.py'):
            expected[Path(p['helpers'])/name]=bundle/'helpers'/name
        for kind in ('device','token'):
            for suffix in ('service','socket'):
                name=p['app']+'-'+kind+'.'+suffix
                expected[Path('/etc/systemd/system')/name]=bundle/'systemd'/name
        for target,source in expected.items():
            if not check(target) or not same_bytes(target,source):
                print('FAIL',target)
                return False
        for name in ('settings.env','ca.cer'):
            if not check(Path(p['settings'])/name):
                print('FAIL isolated settings or CA')
                return False
        print('OK isolated static deployment files and UID/GID separation')
        return True
    except (OSError,KeyError,ValueError):
        print('FAIL isolated deployment preflight')
        return False


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--repair',action='store_true')
    p.add_argument('--isolated-bundle',type=Path,help='generated isolated deployment directory (read-only check)')
    args=p.parse_args()
    if args.isolated_bundle:
        if args.repair:
            p.error('isolated repair not enabled')
        return int(not check_isolated(args.isolated_bundle))
    paths=HELPERS+UNITS+RECOVERY+RECOVERY_UNITS+('/etc/agent-access-manager/settings.env',)
    if args.repair:
        paths+=REPAIR+REPAIR_UNITS
    bad=False
    for name in paths:
        ok=check(Path(name))
        if ok and name in EXPECTED:
            ok=same_bytes(Path(name),ROOT/EXPECTED[name])
        bad|=not ok
        print('OK' if ok else 'FAIL',name)
    return int(bad)
if __name__=='__main__':
    raise SystemExit(main())
