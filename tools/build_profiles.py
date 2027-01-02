"""Closed build profiles. No caller-controlled resource names or deployment paths."""
import json
from pathlib import Path
import shutil

PRODUCTION = {
    'app': 'codex-mobile-link', 'account': 'nas-codex',
    'upstream': '/home/nas-codex/codex-mobile', 'settings': '/etc/agent-access-manager',
    'helpers': '/usr/local/libexec/agent-access-manager', 'port': 3443,
}
ISOLATED = {
    'app': 'aam-isolated-test', 'account': 'aam-iso-codex',
    'upstream': '/srv/aam-isolated-test/codex-mobile', 'settings': '/etc/aam-isolated-test',
    'helpers': '/usr/local/libexec/aam-isolated-test', 'port': 43443,
}
PROFILES = {'production': PRODUCTION, 'isolated-test': ISOLATED}


def profile(name):
    if name not in PROFILES:
        raise ValueError('unknown build profile')
    p = dict(PROFILES[name])
    p.update(profile=name, desktop=p['app']+'.Application', gateway='/app/'+p['app'],
             package_account=p['app'], package_group=p['app'], data=p['upstream']+'/data',
             http_socket='link.sock', device_socket='/run/'+p['app']+'-device.sock',
             token_socket='/run/'+p['app']+'-token.sock',
             logs='/var/log/'+p['app'], temporary='/var/tmp/'+p['app'],
             writes=False, repair=(name=='production'))
    return p


def render(text, p):
    # Exact fixed source literals only. Same business code; fixed resource binding.
    if p['profile'] == 'production':
        return text
    for old, new in (
        (PRODUCTION['upstream'], p['upstream']),
        (PRODUCTION['helpers'], p['helpers']),
        (PRODUCTION['settings'], p['settings']),
        (PRODUCTION['account'], p['account']),
        (PRODUCTION['app'], p['app']),
    ):
        text = text.replace(old, new)
    return text.replace("PROFILE = 'production'", "PROFILE = 'isolated-test'")


def write_text(path, text, mode=0o644):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(mode)


# Runtime guard is generated only for isolated builds and shared by the gateway
# and installed helper bundle. Fail closed on symlinks/aliases, UID collisions,
# unexpected writable trusted ancestors or unexpected production identities.
GUARD = '''"""Generated fixed isolated profile guard. Never writes deployment resources."""
import os
from pathlib import Path
import pwd
import stat

APP = "aam-isolated-test"
ACCOUNT = "aam-iso-codex"
ROOT = Path("/srv/aam-isolated-test/codex-mobile")
SETTINGS = Path("/etc/aam-isolated-test")
HELPERS = Path("/usr/local/libexec/aam-isolated-test")

def path_check(path, owner=None, directory=None):
    path = Path(path)
    if not path.is_absolute() or ".." in path.parts:
        raise ValueError("unsafe isolated path")
    for part in (path, *path.parents):
        info = part.lstat()
        if stat.S_ISLNK(info.st_mode):
            raise ValueError("isolated path alias")
        if part != path and (not stat.S_ISDIR(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022):
            raise ValueError("untrusted isolated parent")
        if part == path:
            if owner is not None and info.st_uid != owner:
                raise ValueError("unexpected isolated owner")
            if directory is True and not stat.S_ISDIR(info.st_mode):
                raise ValueError("expected isolated directory")
            if directory is False and not stat.S_ISREG(info.st_mode):
                raise ValueError("expected isolated file")
            if owner == 0 and info.st_mode & 0o022:
                raise ValueError("writable isolated trusted path")

def identities():
    app, service = pwd.getpwnam(APP).pw_uid, pwd.getpwnam(ACCOUNT).pw_uid
    forbidden = {0}
    for name in ("codex-mobile-link", "nas-codex"):
        try:
            forbidden.add(pwd.getpwnam(name).pw_uid)
        except KeyError:
            pass
    if app == service or app in forbidden or service in forbidden:
        raise ValueError("isolated UID collision")
    return app, service

def upstream_check():
    _, service = identities()
    if os.getuid() != service:
        raise ValueError("wrong isolated service account")
    path_check(ROOT, 0, True)
    for relative in ("server.js", "package-lock.json", "src/auth/devices.js"):
        path_check(ROOT / relative, 0, False)
    data = ROOT / "data"
    path_check(data, service, True)
    if stat.S_IMODE(data.stat().st_mode) != 0o700:
        raise ValueError("unsafe isolated data mode")
    for p in data.rglob("*"):
        if p.is_symlink() or p.lstat().st_uid != service or (p.is_file() and p.stat().st_nlink != 1):
            raise ValueError("unsafe isolated data member")

def token_check():
    upstream_check()
    path_check(ROOT / "codex.config.json", pwd.getpwnam(ACCOUNT).pw_uid, False)
    if (ROOT / "codex.config.json").stat().st_nlink != 1:
        raise ValueError("isolated config alias")
'''

# Lifecycle checks run before shell accesses any PID/socket or lock. Platform
# aliases are rejected rather than guessing a fnOS path mapping.
CALLBACK_GUARD = """ /usr/bin/python3 -E -s - "${TRIM_APPDEST:-}" "${TRIM_PKGVAR:-}" <<'AAM_ISOLATION'
import pathlib, sys
for value in sys.argv[1:]:
    p = pathlib.Path(value)
    if (not p.is_absolute() or '..' in p.parts or 'aam-isolated-test' not in p.parts
            or any(part in ('codex-mobile-link','nas-codex','agent-access-manager') for part in p.parts)):
        raise SystemExit('isolated package path mismatch')
    if any(x.is_symlink() for x in (p, *p.parents)):
        raise SystemExit('isolated package path alias')
AAM_ISOLATION
"""


def stage_isolated(package, p):
    for path in (package/'manifest', package/'app/ui/config',
                 package/'app/server/server.py', package/'app/server/index.html',
                 package/'app/server/device-ui/api.mjs', package/'app/server/dashboard-ui/api.mjs',
                 package/'app/server/network-ui/api.mjs', package/'app/server/certificate-ui/api.mjs',
                 package/'app/server/public_ca.py', package/'app/server/launch.py',
                 package/'app/server/production_gate.py'):
        text = render(path.read_text(),p)
        if path.name == 'launch.py':
            text = text.replace('import sys\n', 'import sys\nfrom isolation_guard import identities, path_check\n')
            text = text.replace('    env={', '''    app, _ = identities()
    if os.getuid() != app:
        raise ValueError('wrong isolated package account')
    if not Path(sys.argv[1]).is_absolute() or 'aam-isolated-test' not in Path(sys.argv[1]).parts:
        raise ValueError('wrong isolated HTTP socket')
    env={''')
            text = text.replace("    env['AAM_DEVICE_ADMIN_TEST_WRITES']='0'",'''    # No isolated configuration may redirect the instance to production paths.
    if set(env) & {'AAM_CODEX_CONFIG','AAM_TLS_DIR','AAM_ISSUER_DIR',
                   'AAM_GATEWAY_SERVICE','AAM_NGINX_CONTAINER','AAM_NGINX_CONFIG',
                   'AAM_IPV4','AAM_FNOS_HTTPS_ORIGIN'}:
        raise ValueError('unsupported isolated setting')
    if env.get('AAM_PORT','43443') != '43443':
        raise ValueError('isolated port mismatch')
    if env.get('AAM_CA_FILE','/etc/aam-isolated-test/ca.cer') != '/etc/aam-isolated-test/ca.cer':
        raise ValueError('isolated CA path mismatch')
    path_check('/etc/aam-isolated-test/ca.cer', 0, False)
    env['AAM_PORT']='43443'
    env['AAM_CA_FILE']='/etc/aam-isolated-test/ca.cer'
    env['AAM_DEVICE_ADMIN_TEST_WRITES']='0' ''')
        if path.name == 'server.py':
            # Repair deliberately unavailable in isolated profile: never call root repair.
            text = text.replace("trigger.connect('/run/aam-isolated-test-repair.sock')",
                                "raise OSError('repair disabled in isolated profile')")
        write_text(path,text)
    launcher=(package/'app/server/launch.py').read_text()
    server=(package/'app/server/server.py').read_text()
    if ("from isolation_guard import identities, path_check" not in launcher
            or "env['AAM_DEVICE_ADMIN_TEST_WRITES']='0'" not in launcher
            or "raise OSError('repair disabled in isolated profile')" not in server
            or '/run/codex-mobile-link-' in server):
        raise ValueError('isolated gateway source binding mismatch')
    write_text(package/'app/server/isolation_guard.py',GUARD)
    for callback in (package/'cmd').iterdir():
        text=callback.read_text().replace('set -eu\n','set -eu\n'+CALLBACK_GUARD,1)
        write_text(callback,text,0o755)


def stage_deployment(root, dest, p):
    """Separate, inert helper bundle. Never installs/starts units or writes NAS paths."""
    inputs = {
        'device-service.py':'adapters/fnos/device/device-service.py',
        'device-query.mjs':'adapters/fnos/device/device-query.mjs',
        'token-server.py':'adapters/fnos/server/token-server.py',
        'production_gate.py':'adapters/fnos/server/production_gate.py',
    }
    for name, source in inputs.items():
        text=render((root/source).read_text(),p)
        if p['profile']=='isolated-test' and name=='device-service.py':
            text=text.replace('import time\n','import time\nfrom isolation_guard import upstream_check\n')
            text=text.replace('def query():\n    try:', 'def query():\n    try:\n        upstream_check()')
            text=text.replace("    try:\n        path = DATA", "    try:\n        upstream_check()\n        path = DATA")
            text=text.replace('def main():\n','def main():\n    upstream_check()\n')
        if p['profile']=='isolated-test' and name=='token-server.py':
            text=text.replace('from pathlib import Path\n','from pathlib import Path\nfrom isolation_guard import token_check\n')
            text=text.replace("Path(os.environ.get('AAM_CODEX_CONFIG', '/srv/aam-isolated-test/codex-mobile/codex.config.json'))",
                              "Path('/srv/aam-isolated-test/codex-mobile/codex.config.json')")
            text=text.replace("            token = json.loads", "            token_check()\n            token = json.loads")
            text=text.replace('def main():\n','def main():\n    token_check()\n')
        if p['profile']=='isolated-test' and name in ('token-server.py','device-service.py'):
            if ('/home/nas-codex/codex-mobile' in text or
                    "pwd.getpwnam('codex-mobile-link')" in text or
                    'from isolation_guard import ' not in text):
                raise ValueError('isolated helper source binding mismatch')
        write_text(dest/'helpers'/name,text)
    for kind in ('device','token'):
        for suffix in ('service','socket'):
            name=PRODUCTION['app']+'-'+kind+'.'+suffix
            text=render((root/'deploy/systemd'/name).read_text(),p)
            if p['profile']=='isolated-test' and suffix=='service':
                text=text.replace('[Service]\n','[Service]\n'
                    'InaccessiblePaths=-/home/nas-codex -/etc/agent-access-manager -/usr/local/libexec/agent-access-manager -/run/codex-mobile-link-device.sock -/run/codex-mobile-link-token.sock\n'
                    'ProtectHome=yes\n')
                text=text.replace('ProtectHome=read-only\n','')
                text=text.replace('EnvironmentFile=-/etc/aam-isolated-test/settings.env\n','')
                text=text.replace('Environment=AAM_DEVICE_ADMIN_TEST_WRITES=0',
                                  'Environment=AAM_DEVICE_ADMIN_TEST_WRITES=0')
                if kind=='token':
                    text += '\nEnvironment=AAM_ADMIN_UID=1000\n'
            if p['profile']=='isolated-test' and suffix=='socket':
                expected=p[kind+'_socket']
                if 'ListenStream='+expected not in text or 'SocketGroup='+p['app'] not in text:
                    raise ValueError('isolated socket binding mismatch')
            write_text(dest/'systemd'/(p['app']+'-'+kind+'.'+suffix),text)
    if p['profile']=='isolated-test':
        write_text(dest/'helpers/isolation_guard.py',GUARD)
        write_text(dest/'settings.env.example','AAM_ADMIN_UID=1000\nAAM_INTERFACE=eno1-ovs\nAAM_PORT=43443\nAAM_CA_FILE=/etc/aam-isolated-test/ca.cer\nAAM_DEVICE_ADMIN_MODE=legacy\nAAM_DEVICE_ADMIN_TEST_WRITES=0\n')
    else:
        write_text(dest/'helpers/production_gate_config.py',(root/'tools/production_gate_config.py').read_text())
        for suffix in ('service','timer'):
            name='codex-mobile-link-authorization.'+suffix
            write_text(dest/'systemd'/name,(root/'deploy/systemd'/name).read_text())
        shutil.copyfile(root/'deploy/settings.env.example',dest/'settings.env.example')
    write_text(dest/'profile.json',json.dumps(p,sort_keys=True,indent=2)+'\n')
