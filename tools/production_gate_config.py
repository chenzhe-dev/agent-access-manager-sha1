"""Root-managed production device approval. Only the fixed local recovery worker writes permits."""
import argparse
import contextlib
import fcntl
import grp
import json
import os
from pathlib import Path
import socket
import stat
import struct
import subprocess
import sys
import tempfile
import time

# Installed alongside the reviewed policy; source checkout is for code-level tests.
if __file__ and Path(__file__).resolve().parent.name == 'tools':
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'adapters/fnos/server'))
import production_gate as gate

WORKER = gate.HELPER_DIR/'production_gate_config.py'
DEVICE_SOCKET = '/run/codex-mobile-link-device.sock'
HELPER_UNIT = 'codex-mobile-link-device.service'
UPSTREAM = 'a6a8c7fe61b016985848271ea0edb0fc83a80988'
PATCH = '63f806a2e071494db6dc5bfa471a72f9f05e67325afeaae154dbec0bdef9eb52'
ERRORS = (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError,
          RecursionError, subprocess.SubprocessError, RuntimeError)


def encode(value):
    return (json.dumps(value,sort_keys=True,indent=2)+'\n').encode()


def trusted_directory(path):
    # Root-only parent chain; never create directories under a package UID.
    for part in (path,*path.parents):
        info=part.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid!=0 or info.st_mode & 0o022:
            raise ValueError('unsafe authorization directory')


def ensure_directory(path):
    trusted_directory(path.parent)
    path.mkdir(mode=0o755,exist_ok=True)
    trusted_directory(path)


def fsync_directory(path):
    fd=os.open(path,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try: os.fsync(fd)
    finally: os.close(fd)


def atomic_write(path, value):
    trusted_directory(path.parent)
    fd,temp=tempfile.mkstemp(prefix='.approval-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as stream:
            os.fchmod(stream.fileno(),0o644)
            stream.write(encode(value))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp,path)
        fsync_directory(path.parent)
    finally:
        if os.path.exists(temp): os.unlink(temp)


def remove(path):
    trusted_directory(path.parent)
    path.unlink(missing_ok=True)
    fsync_directory(path.parent)


@contextlib.contextmanager
def locked():
    if os.geteuid()!=0 or gate.PROFILE!='production':
        raise ValueError('root production worker required')
    ensure_directory(gate.INTENT.parent)
    ensure_directory(gate.AUTHORIZATION.parent)
    path=gate.INTENT.parent/'device-approval.lock'
    fd=os.open(path,os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW|os.O_NONBLOCK|os.O_CLOEXEC,0o600)
    try:
        info=os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid!=0 or info.st_mode&0o077 or info.st_nlink!=1:
            raise ValueError('unsafe authorization lock')
        fcntl.flock(fd,fcntl.LOCK_EX)
        yield
    finally: os.close(fd)


def verify_app_dir(app_dir):
    app_dir=Path(app_dir)
    if (not app_dir.is_absolute() or app_dir.parts[-2:]!=('@appcenter',gate.APP_ACCOUNT)
            or app_dir.resolve()!=app_dir):
        raise ValueError('invalid application path')
    return app_dir


def process_environment(pid):
    raw=(Path('/proc')/str(pid)/'environ').read_bytes()
    result={}
    for item in raw.split(b'\0'):
        if item.startswith(b'AAM_'):
            key,sep,value=item.partition(b'=')
            if not sep or os.fsdecode(key) in result: raise ValueError('invalid process environment')
            result[os.fsdecode(key)]=os.fsdecode(value)
    return result


def process_command(pid, expected):
    raw=(Path('/proc')/str(pid)/'cmdline').read_bytes()
    if raw.split(b'\0') != [os.fsencode(v) for v in expected]+[b'']:
        raise ValueError('unexpected running command')


def discover(app_dir):
    """Fixed local listeners, not browser input or package-controlled PID files."""
    app,helper=gate.identities()
    path=verify_app_dir(app_dir)/'link.sock'
    info=path.lstat()
    if not stat.S_ISSOCK(info.st_mode) or info.st_uid!=app:
        raise ValueError('invalid gateway socket')
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as conn:
        conn.settimeout(2)
        conn.connect(str(path))
        pid,uid,_=struct.unpack('3i',conn.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
        if uid!=app or pid<=1: raise ValueError('wrong gateway peer')
        # No forged administrator identity; existing anonymous readiness check.
        conn.sendall(b'GET / HTTP/1.0\r\n\r\n')
        with conn.makefile('rb') as stream:
            if not stream.readline(256).startswith(b'HTTP/1.0 403'):
                raise RuntimeError('gateway not ready')
    result=subprocess.run(['/usr/bin/systemctl','show','--property=MainPID','--value',HELPER_UNIT],
                          check=True,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=3,
                          env={'PATH':'/usr/bin:/bin'},text=True)
    helper_pid=int(result.stdout.strip())
    if helper_pid<=1:
        # The existing socket-activated helper may not have started after NAS boot.
        # Trigger a read-only app-UID probe, never start/stop a service as root.
        live_ready()
        result=subprocess.run(['/usr/bin/systemctl','show','--property=MainPID','--value',HELPER_UNIT],
                              check=True,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=3,
                              env={'PATH':'/usr/bin:/bin'},text=True)
        helper_pid=int(result.stdout.strip())
    if helper_pid<=1: raise RuntimeError('helper not ready')
    gate.process_start(helper_pid,helper)
    return pid,helper_pid


def probe(writable=False):
    """Executed with the existing app UID, never root; list only, no device data returned."""
    app,_=gate.identities()
    if os.getuid()!=app: return False
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as conn:
        conn.settimeout(4)
        conn.connect(DEVICE_SOCKET)
        conn.sendall(b'{"action":"list"}\n')
        with conn.makefile('rb') as stream:
            raw=stream.readline(256*1024+1)
    if not raw.endswith(b'\n') or len(raw)>256*1024:return False
    body=json.loads(raw,object_pairs_hook=gate.unique)
    return (body.get('ok') is True and body.get('mode')=='live'
            and body.get('capabilities',{}).get('list') is True
            and (not writable or all(body['capabilities'].get(k) is True for k in ('approve','deny','revoke'))))


def live_ready(writable=False):
    app,_=gate.identities()
    # Never execute upstream/user code as root, or expose root to device list payloads.
    result=subprocess.run(['/usr/bin/python3','-E','-s',str(WORKER), '_probe_writable' if writable else '_probe'],
                          user=app,group=grp.getgrnam(gate.APP_ACCOUNT).gr_gid,extra_groups=[],
                          cwd='/',env={'PATH':'/usr/bin:/bin'},stdin=subprocess.DEVNULL,
                          stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=6)
    return result.returncode==0


def make_candidate(args, approved=None):
    """Inert candidate; no write, no migration from an old runtime permit."""
    gate.precise_origin(args.origin)
    app_dir=verify_app_dir(args.app_dir)
    if approved is None:
        approved=json.loads(gate.trusted_bytes(args.approved_build_info,2*1024*1024),object_pairs_hook=gate.unique)
    if (approved['appname']!=gate.APP_ACCOUNT or approved['build_profile']['profile']!='production'
            or approved['upstream_commit']!=UPSTREAM or approved['patch_sha256']!=PATCH):
        raise ValueError('not the reviewed production artifact')
    inner_raw=gate.application_bytes(app_dir/'build-info.json')
    inner=json.loads(inner_raw,object_pairs_hook=gate.unique)
    if any(approved.get(key)!=value for key,value in inner.items()):
        raise ValueError('installed build-info differs from reviewed artifact')
    # Verify all packaged server modules and UI assets in the root-reviewed manifest.
    files=approved['files']
    for name in ('server.py','launch.py','production_gate.py'):
        if 'app/server/'+name not in files: raise ValueError('missing reviewed server fingerprint')
    for name,metadata in files.items():
        path=Path(name)
        if path.is_absolute() or '..' in path.parts: raise ValueError('invalid reviewed path')
        if name.startswith('app/'):
            if gate.file_digest(app_dir/path.relative_to('app'))!=metadata['sha256']:
                raise ValueError('application fingerprint mismatch')
    for name in ('device-service.py','device-query.mjs','production_gate.py','production_gate_config.py'):
        if gate.digest(gate.trusted_bytes(gate.HELPER_DIR/name,2*1024*1024))!=approved['deployment_files']['helpers/'+name]:
            raise ValueError('helper fingerprint mismatch')
    app,helper=gate.identities()
    generation=gate.application_bytes(app_dir/gate.GENERATION)
    if len(generation)!=65 or not gate.HEX.fullmatch(generation[:-1].decode('ascii')) or generation[-1:]!=b'\n':
        raise ValueError('missing install generation')
    process_command(args.http_pid,['/usr/bin/python3','-E','-s',app_dir/'server/server.py',app_dir/'link.sock'])
    process_command(args.helper_pid,['/usr/bin/python3',gate.HELPER_DIR/'device-service.py'])
    http_env,helper_env=process_environment(args.http_pid),process_environment(args.helper_pid)
    if (http_env.get('AAM_DEVICE_ADMIN_TEST_WRITES')!='0'
            or helper_env.get('AAM_DEVICE_ADMIN_TEST_WRITES')!='0'
            or helper_env.get('AAM_DEVICE_ADMIN_MODE')!='patched'
            or helper_env.get('AAM_DEVICE_ADMIN_REVIEW_QUERY','0')!='0'):
        raise ValueError('unsafe service configuration')
    cfg={'schema':gate.SCHEMA,'http_enabled':args.http,'helper_enabled':args.helper,
         'origin':args.origin,'ca_sha256':None,'system_ca_sha256':None,'source_commit':inner['source_commit'],'version':inner['version'],
         'boot_id':gate.boot_id(),'http_pid':args.http_pid,'helper_pid':args.helper_pid,
         'http_start':gate.process_start(args.http_pid,app),'helper_start':gate.process_start(args.helper_pid,helper),
         'http_uid':app,'helper_uid':helper,'app_dir':str(app_dir),'build_sha256':gate.digest(inner_raw),
         'http_sha256':files['app/server/server.py']['sha256'],
         'helper_sha256':approved['deployment_files']['helpers/device-service.py'],
         'policy_sha256':files['app/server/production_gate.py']['sha256'],
         'generation_sha256':gate.digest(generation),'install_inode':app_dir.stat().st_ino,'settings_sha256':gate.digest(gate.trusted_bytes(gate.SETTINGS)),
         'http_env_sha256':gate.environment_digest(http_env),'helper_env_sha256':gate.environment_digest(helper_env),
         'intent_sha256':None}
    if args.http_pid==args.helper_pid or cfg['policy_sha256']!=approved['deployment_files']['helpers/production_gate.py']:
        raise ValueError('identity or policy mismatch')
    if args.use_ca: cfg['ca_sha256']=gate.digest(gate.trusted_bytes(gate.CA,1024*1024))
    else: cfg['system_ca_sha256']=gate.digest(gate.system_ca_bytes())
    if not gate.tls_valid(cfg): raise RuntimeError('origin TLS verification failed')
    return cfg


def candidate_args(origin,app_dir,use_ca):
    from types import SimpleNamespace
    http,helper=discover(app_dir)
    return SimpleNamespace(origin=origin,app_dir=app_dir,use_ca=use_ca,http_pid=http,helper_pid=helper,http=True,helper=True)


def status(state,fingerprint=None):
    atomic_write(gate.STATUS,{'state':state,'intent_sha256':fingerprint,'boot':gate.boot_id(),'at':time.monotonic()})


def revoke():
    # Intent FIRST: even a crash before deleting the old runtime file is fail-closed.
    remove(gate.INTENT)
    remove(gate.AUTHORIZATION)
    status('disabled')
    return 'disabled'


def publish(cfg,intent,fingerprint):
    if not live_ready(): raise RuntimeError('upstream not ready or incompatible')
    # Refuse changes during checks; no old authorization is reused.
    args=candidate_args(cfg['origin'],cfg['app_dir'],cfg['ca_sha256'] is not None)
    fresh=make_candidate(args,intent['approved'])
    if fresh!=cfg: raise RuntimeError('process or configuration changed during verification')
    _,current=gate.read_intent()
    if current!=fingerprint: raise ValueError('persistent authorization changed')
    cfg={**fresh,'intent_sha256':fingerprint}
    try:
        if gate.read_config()==cfg and live_ready(writable=True):
            status('enabled',fingerprint)
            return 'enabled'
    except ERRORS: pass
    atomic_write(gate.AUTHORIZATION,cfg)
    try:
        gate.read_config()
        if not live_ready(writable=True): raise RuntimeError('helper did not confirm current gate')
    except ERRORS:
        remove(gate.AUTHORIZATION)
        raise
    status('enabled',fingerprint)
    return 'enabled'


def enable(args):
    # Explicit root action only; replace old decision, never silently restore on failed approval.
    revoke()
    approved=json.loads(gate.trusted_bytes(args.approved_build_info,2*1024*1024),object_pairs_hook=gate.unique)
    cfg=make_candidate(candidate_args(args.origin,args.app_dir,args.use_ca),approved)
    intent={'schema':gate.INTENT_SCHEMA,'static':{key:cfg[key] for key in gate.STATIC_KEYS},'approved':approved,'blocked':False}
    if not live_ready(): raise RuntimeError('upstream not ready or incompatible')
    atomic_write(gate.INTENT,intent)
    try:
        return publish(cfg,intent,gate.digest(encode(intent)))
    except ERRORS:
        revoke()
        raise


def recover():
    fingerprint=None
    try:
        intent,fingerprint=gate.read_intent()
    except FileNotFoundError:
        remove(gate.AUTHORIZATION)
        status('disabled')
        return 'disabled'
    except ERRORS:
        remove(gate.AUTHORIZATION)
        status('needs_reauthorization')
        return 'needs_reauthorization'
    if intent['blocked']:
        remove(gate.AUTHORIZATION)
        status('needs_reauthorization',fingerprint)
        return 'needs_reauthorization'
    try:
        try: gate.read_config()
        except ERRORS:
            remove(gate.AUTHORIZATION)
            status('checking',fingerprint)
        static=intent['static']
        gate.ca_bytes(static)
        cfg=make_candidate(candidate_args(static['origin'],static['app_dir'],static['ca_sha256'] is not None),intent['approved'])
        if any(cfg[key]!=static[key] for key in gate.STATIC_KEYS):
            raise ValueError('approval conditions changed')
        return publish(cfg,intent,fingerprint)
    except (ValueError,TypeError,KeyError,IndexError,AttributeError,RecursionError):
        # Sticky invalidation: reverting files/versions cannot resurrect the approval.
        intent['blocked']=True
        atomic_write(gate.INTENT,intent)
        remove(gate.AUTHORIZATION)
        status('needs_reauthorization',gate.digest(encode(intent)))
        return 'needs_reauthorization'
    except ERRORS:
        remove(gate.AUTHORIZATION)
        status('error',fingerprint)
        return 'error'


def query_status():
    try:
        cfg=gate.read_config()
        writable=gate.both_enabled(cfg) and gate.tls_valid(cfg) and live_ready(writable=True)
    except ERRORS: writable=False
    return gate.authorization_status(writable)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    commands=p.add_subparsers(dest='command',required=True)
    e=commands.add_parser('enable',help='explicitly approve the reviewed installation and generate current permit')
    e.add_argument('--approved-build-info',type=Path,required=True)
    e.add_argument('--app-dir',type=Path,required=True)
    e.add_argument('--origin',required=True)
    e.add_argument('--use-ca',action='store_true')
    for name in ('disable','status','recover','_probe','_probe_writable'): commands.add_parser(name)
    args=p.parse_args()
    try:
        if args.command in ('_probe','_probe_writable'): return 0 if probe(args.command=='_probe_writable') else 1
        if os.geteuid()!=0 or gate.PROFILE!='production':
            raise ValueError('root production worker required')
        # Do not run root management from package-controlled or arbitrary checkout paths.
        gate.trusted_bytes(WORKER,2*1024*1024)
        if Path(__file__).resolve()!=WORKER: raise ValueError('use installed root worker')
        with locked():
            state={'enable':lambda:enable(args),'disable':revoke,'recover':recover,'status':query_status}[args.command]()
        print(json.dumps({'state':state}))
        return 0 if state in ('enabled','disabled') else 1
    except ERRORS:
        print('authorization unavailable or invalid; verify reviewed deployment and keep writes disabled',file=sys.stderr)
        return 1


if __name__=='__main__':
    raise SystemExit(main())
