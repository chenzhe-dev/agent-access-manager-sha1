"""Read-only installed-path/ownership check; never starts services or reads secrets."""
import argparse
import hashlib
import os
from pathlib import Path
import stat

HELPERS = (
    '/usr/local/libexec/agent-access-manager/device-service.py',
    '/usr/local/libexec/agent-access-manager/device-query.mjs',
    '/usr/local/libexec/agent-access-manager/token-server.py',
)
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
    REPAIR[0]:'adapters/fnos/repair/repair.py',
    REPAIR[1]:'adapters/fnos/server/linkprobe.py',
    **{name:'deploy/systemd/'+Path(name).name for name in UNITS+REPAIR_UNITS},
}

def same_bytes(path, source):
    try:
        return hashlib.sha256(path.read_bytes()).digest()==hashlib.sha256(source.read_bytes()).digest()
    except OSError:
        return False

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--repair',action='store_true')
    args=p.parse_args()
    paths=HELPERS+UNITS+('/etc/agent-access-manager/settings.env',)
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
