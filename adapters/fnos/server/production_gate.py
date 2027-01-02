"""Fail-closed production device-write authorization; no configuration writes."""
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import pwd
import re
import socket
import ssl
import stat
import time
from urllib.parse import urlsplit

# The builder renders only this constant for isolated-test packages.
PROFILE = 'production'
LOADED_POLICY_SHA256 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
AUTHORIZATION = Path('/run/agent-access-manager/device-approval.json')
CA = Path('/etc/agent-access-manager/device-approval-ca.pem')
HELPER_DIR = Path('/usr/local/libexec/agent-access-manager')
APP_ACCOUNT = 'codex-mobile-link'
HELPER_ACCOUNT = 'nas-codex'
SCHEMA = 'aam-production-write/2'
INTENT_SCHEMA = 'aam-production-intent/1'
INTENT = Path('/etc/agent-access-manager/device-approval-intent.json')
STATUS = Path('/run/agent-access-manager/device-approval-status.json')
SETTINGS = Path('/etc/agent-access-manager/settings.env')
GENERATION = '.authorization-generation'
STATIC_KEYS = {'origin','ca_sha256','system_ca_sha256','source_commit','version','app_dir','build_sha256',
               'http_sha256','helper_sha256','policy_sha256','generation_sha256','settings_sha256',
               'http_uid','helper_uid','http_env_sha256','helper_env_sha256','install_inode'}
STATUS_CODES = {'checking','error','needs_reauthorization','enabled','disabled'}
KEYS = {'schema','http_enabled','helper_enabled','origin','ca_sha256',
        'source_commit','version','boot_id','http_pid','http_start','helper_pid','helper_start',
        'app_dir','build_sha256','http_sha256','helper_sha256','policy_sha256'} | STATIC_KEYS | {'intent_sha256'}
HEX = re.compile(r'[0-9a-f]{64}\Z')


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate key')
        result[key] = value
    return result


def precise_origin(value):
    """Accept a single canonical browser HTTPS origin, not a URL or pattern."""
    if not isinstance(value, str) or len(value) > 300 or not value.isascii():
        raise ValueError('invalid origin')
    u = urlsplit(value)
    if (u.scheme != 'https' or not u.hostname or u.username is not None
            or u.password is not None or u.path or u.query or u.fragment
            or any(ord(c) <= 32 or ord(c) == 127 for c in value)
            or u.port == 0):
        raise ValueError('invalid origin')
    host = u.hostname
    if ':' in host:
        if '%' in host:
            raise ValueError('IPv6 zone not allowed')
        host = '['+ipaddress.IPv6Address(host).compressed+']'
    else:
        if not re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*', host):
            raise ValueError('invalid hostname')
        if re.fullmatch(r'[0-9.]+', host):
            host = str(ipaddress.IPv4Address(host))
    canonical = 'https://' + host + (':'+str(u.port) if u.port not in (None,443) else '')
    if canonical != value:
        raise ValueError('origin not canonical')
    return u


def trusted_bytes(path, limit=65536):
    """Open each root-owned, non-writable directory using no-follow dirfds."""
    path = Path(path)
    if not path.is_absolute() or '..' in path.parts:
        raise ValueError('unsafe trusted path')
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
    fd = os.open('/', flags)
    try:
        for name in path.parts[1:-1]:
            info = os.fstat(fd)
            if info.st_uid != 0 or info.st_mode & 0o022:
                raise ValueError('untrusted directory')
            child = os.open(name, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        info = os.fstat(fd)
        if info.st_uid != 0 or info.st_mode & 0o022:
            raise ValueError('untrusted directory')
        file_fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC,
                          dir_fd=fd)
        with os.fdopen(file_fd,'rb') as stream:
            info = os.fstat(stream.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022
                    or info.st_nlink != 1 or info.st_size > limit):
                raise ValueError('untrusted file')
            data = stream.read(limit+1)
            if len(data) > limit:
                raise ValueError('oversized authorization input')
            return data
    finally:
        os.close(fd)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def application_bytes(path):
    # Package-owned files are not root trust anchors. Anchor each directory
    # with no-follow dirfds even when root recovery reads an approved payload.
    path = Path(path)
    if not path.is_absolute() or '..' in path.parts or path.resolve()!=path:
        raise ValueError('aliased application file')
    flags=os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW|os.O_CLOEXEC
    parent=os.open('/',flags)
    try:
        for name in path.parts[1:-1]:
            child=os.open(name,flags,dir_fd=parent)
            os.close(parent)
            parent=child
        fd=os.open(path.name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK|os.O_CLOEXEC,dir_fd=parent)
        with os.fdopen(fd,'rb') as stream:
            info=os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1 or info.st_size>2*1024*1024:
                raise ValueError('invalid application file')
            data=stream.read(2*1024*1024+1)
    finally:
        os.close(parent)
    if len(data)>2*1024*1024:
        raise ValueError('oversized application file')
    return data


def file_digest(path):
    return digest(application_bytes(path))


def process_start(pid, uid):
    if type(pid) is not int or pid <= 1:
        raise ValueError('invalid pid')
    path = Path('/proc')/str(pid)
    if path.stat().st_uid != uid:
        raise ValueError('wrong process owner')
    # comm may contain parentheses/spaces; after final ')' field 3 starts.
    fields = (path/'stat').read_text().rsplit(')',1)[1].split()
    if fields[0] in ('Z','X','x'):
        raise ValueError('process not running')
    return int(fields[19])


def boot_id():
    return Path('/proc/sys/kernel/random/boot_id').read_text().strip()


def identities():
    app = pwd.getpwnam(APP_ACCOUNT).pw_uid
    helper = pwd.getpwnam(HELPER_ACCOUNT).pw_uid
    if app == helper or not app or not helper:
        raise ValueError('invalid accounts')
    return app, helper


def system_ca_bytes():
    # Use the compiled system CA bundle only (ignore process-level SSL_CERT_FILE /
    # SSL_CERT_DIR overrides and lazy directory trust). Root approval pins its bytes.
    path=ssl.get_default_verify_paths().openssl_cafile
    if not path: raise ValueError('no system CA bundle; configure reviewed CA')
    return trusted_bytes(Path(path).resolve(strict=True), 2*1024*1024)


def ca_bytes(cfg):
    value = cfg['ca_sha256']
    if value is None:
        expected=cfg['system_ca_sha256']
        if not isinstance(expected,str) or not HEX.fullmatch(expected):
            raise ValueError('invalid system CA digest')
        raw=system_ca_bytes()
        if digest(raw)!=expected: raise ValueError('system CA changed')
        return raw
    if cfg['system_ca_sha256'] is not None or not isinstance(value,str) or not HEX.fullmatch(value):
        raise ValueError('invalid CA digest')
    raw = trusted_bytes(CA, 1024*1024)
    if digest(raw) != value:
        raise ValueError('CA changed')
    return raw


def environment_digest(env):
    # Only service-specific settings; systemd/boot/shell environment is not authorization.
    return digest(json.dumps({k:v for k,v in env.items() if k.startswith('AAM_')},
                             sort_keys=True,separators=(',',':')).encode())


def read_intent():
    raw = trusted_bytes(INTENT, 2*1024*1024)
    value = json.loads(raw, object_pairs_hook=unique)
    if (not isinstance(value,dict) or set(value)!={'schema','static','approved','blocked'}
            or value['schema']!=INTENT_SCHEMA or not isinstance(value['static'],dict)
            or set(value['static'])!=STATIC_KEYS or not isinstance(value['approved'],dict)
            or type(value['blocked']) is not bool):
        raise ValueError('invalid persistent authorization')
    return value, digest(raw)


def authorization_status(writable=False):
    # Status is descriptive; it can never grant an operation.
    if PROFILE!='production':
        return None
    try:
        intent, fingerprint=read_intent()
        if intent['blocked']: return 'needs_reauthorization'
    except FileNotFoundError:
        return 'disabled'
    except (OSError,ValueError,TypeError,KeyError,RecursionError):
        return 'needs_reauthorization'
    if writable:
        return 'enabled'
    try:
        status=json.loads(trusted_bytes(STATUS,4096),object_pairs_hook=unique)
        age=time.monotonic()-status['at']
        if (status['boot']==boot_id() and status['intent_sha256']==fingerprint
                and 0<=age<=60 and status['state'] in ('checking','needs_reauthorization')):
            return status['state']
        # A previous enabled result cannot be used when current live capability is false.
    except (OSError,ValueError,TypeError,KeyError,RecursionError):
        pass
    return 'error'


def read_config():
    cfg = json.loads(trusted_bytes(AUTHORIZATION,8192),object_pairs_hook=unique)
    if not isinstance(cfg,dict) or set(cfg)!=KEYS or cfg['schema']!=SCHEMA:
        raise ValueError('invalid authorization schema')
    if any(type(cfg[k]) is not bool for k in ('http_enabled','helper_enabled')):
        raise ValueError('invalid gate flags')
    precise_origin(cfg['origin'])
    if not isinstance(cfg['source_commit'],str) or not re.fullmatch('[0-9a-f]{40}',cfg['source_commit']):
        raise ValueError('invalid commit')
    if not isinstance(cfg['version'],str) or not re.fullmatch(r'\d+\.\d+\.\d+(?:-\d+)?',cfg['version']):
        raise ValueError('invalid version')
    for key in ('http_sha256','helper_sha256','policy_sha256','build_sha256','intent_sha256',
                'generation_sha256','settings_sha256','http_env_sha256','helper_env_sha256'):
        if not isinstance(cfg[key],str) or not HEX.fullmatch(cfg[key]):
            raise ValueError('invalid fingerprint')
    intent, fingerprint = read_intent()
    if (intent['blocked'] or cfg['intent_sha256']!=fingerprint or
            any(cfg[key]!=intent['static'][key] for key in STATIC_KEYS)):
        raise ValueError('persistent authorization changed')
    if cfg['boot_id'] != boot_id():
        raise ValueError('boot changed')
    if any(type(cfg[k]) is not int or cfg[k] <= 0 for k in ('http_pid','helper_pid','http_start','helper_start')):
        raise ValueError('invalid process binding')
    app, helper = identities()
    if (type(cfg['http_uid']) is not int or type(cfg['helper_uid']) is not int
            or (cfg['http_uid'],cfg['helper_uid'])!=(app,helper)):
        raise ValueError('identity changed')
    if (cfg['http_pid']==cfg['helper_pid']
            or process_start(cfg['http_pid'],app)!=cfg['http_start']
            or process_start(cfg['helper_pid'],helper)!=cfg['helper_start']):
        raise ValueError('process changed')
    app_dir = Path(cfg['app_dir'])
    if (not app_dir.is_absolute() or app_dir.parts[-2:]!=('@appcenter',APP_ACCOUNT)
            or app_dir.resolve()!=app_dir):
        raise ValueError('invalid application path')
    if (digest(trusted_bytes(SETTINGS))!=cfg['settings_sha256']
            or file_digest(app_dir/GENERATION)!=cfg['generation_sha256']
            or type(cfg['install_inode']) is not int or app_dir.stat().st_ino!=cfg['install_inode']):
        raise ValueError('deployment generation or settings changed')
    raw=application_bytes(app_dir/'build-info.json')
    if digest(raw)!=cfg['build_sha256']:
        raise ValueError('build changed')
    info=json.loads(raw,object_pairs_hook=unique)
    if (info.get('source_commit')!=cfg['source_commit'] or info.get('version')!=cfg['version']
            or info.get('appname')!=APP_ACCOUNT or info.get('build_profile',{}).get('profile')!='production'):
        raise ValueError('build mismatch')
    if (file_digest(app_dir/'server/server.py')!=cfg['http_sha256']
            or file_digest(app_dir/'server/production_gate.py')!=cfg['policy_sha256']
            or digest(trusted_bytes(HELPER_DIR/'device-service.py',2*1024*1024))!=cfg['helper_sha256']
            or digest(trusted_bytes(HELPER_DIR/'production_gate.py',2*1024*1024))!=cfg['policy_sha256']):
        raise ValueError('code fingerprint mismatch')
    ca_bytes(cfg)
    return cfg


def authorization(role, source_file, loaded_hash, peer_pid=None):
    """Both independently read and validate the root authorization every time."""
    if PROFILE!='production':
        return None
    try:
        cfg=read_config()
        app, helper=identities()
        expected=(Path(cfg['app_dir'])/'server/server.py' if role=='http'
                  else HELPER_DIR/'device-service.py')
        expected_uid=app if role=='http' else helper
        if (role not in ('http','helper') or Path(source_file).resolve()!=expected
                or loaded_hash!=cfg[role+'_sha256'] or LOADED_POLICY_SHA256!=cfg['policy_sha256']
                or os.getuid()!=expected_uid or os.getpid()!=cfg[role+'_pid']
                or environment_digest(os.environ)!=cfg[role+'_env_sha256']
                or (peer_pid is not None and peer_pid!=cfg['http_pid'])):
            return None
        return cfg
    except (OSError,ValueError,TypeError,KeyError,IndexError,AttributeError,RecursionError):
        return None


def both_enabled(cfg):
    return bool(cfg and cfg['http_enabled'] is True and cfg['helper_enabled'] is True)


def tls_valid(cfg):
    """HTTP process only: normal chain and hostname verification to fixed origin."""
    try:
        u=precise_origin(cfg['origin'])
        ca=ca_bytes(cfg)
        ctx=ssl.create_default_context(cadata=ca.decode('ascii'))
        with socket.create_connection((u.hostname,u.port or 443),timeout=2) as raw:
            with ctx.wrap_socket(raw,server_hostname=u.hostname):
                return True
    except (OSError,ValueError,TypeError,KeyError,UnicodeError):
        return False
