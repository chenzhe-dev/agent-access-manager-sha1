"""Root-only, inert authorization candidate generator and read-only status.

Never installs authorization, modifies services, or enables writes itself.
Execute only from reviewed, administrator-controlled source on the target NAS.
"""
import argparse
import json
import os
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'adapters/fnos/server'))
import production_gate as gate


def make_candidate(args):
    gate.precise_origin(args.origin)
    app_dir=Path(args.app_dir)
    if (not app_dir.is_absolute() or app_dir.parts[-2:]!=('@appcenter',gate.APP_ACCOUNT)
            or app_dir.resolve()!=app_dir):
        raise ValueError('invalid application path')
    # User must review/reconcile this outer build-info from the approved artifact.
    approved=json.loads(gate.trusted_bytes(args.approved_build_info,2*1024*1024),object_pairs_hook=gate.unique)
    if approved['appname']!=gate.APP_ACCOUNT or approved['build_profile']['profile']!='production':
        raise ValueError('not a production artifact')
    inner_raw=gate.application_bytes(app_dir/'build-info.json')
    inner=json.loads(inner_raw,object_pairs_hook=gate.unique)
    if any(approved.get(key)!=value for key,value in inner.items()):
        raise ValueError('installed build-info differs from reviewed artifact')
    # Match both installed role files, launcher and shared production policy
    # with the same reviewed source build and verified deployment attachment.
    for name in ('server.py','launch.py','production_gate.py'):
        if gate.file_digest(app_dir/'server'/name)!=approved['files']['app/server/'+name]['sha256']:
            raise ValueError('application fingerprint mismatch')
    for name in ('device-service.py','device-query.mjs','production_gate.py'):
        if gate.digest(gate.trusted_bytes(gate.HELPER_DIR/name,2*1024*1024))!=approved['deployment_files']['helpers/'+name]:
            raise ValueError('helper fingerprint mismatch')
    app, helper=gate.identities()
    # Do not authorize an unrelated process sharing the service/account UID.
    def verify_command(pid, script):
        args=(Path('/proc')/str(pid)/'cmdline').read_bytes().split(b'\0')
        if os.fsencode(script) not in args:
            raise ValueError('unexpected running command')
    verify_command(args.http_pid, app_dir/'server/server.py')
    verify_command(args.helper_pid, gate.HELPER_DIR/'device-service.py')
    cfg={'schema':gate.SCHEMA,'http_enabled':args.http,'helper_enabled':args.helper,
         'origin':args.origin,'ca_sha256':None,
         'source_commit':inner['source_commit'],'version':inner['version'],
         'boot_id':gate.boot_id(),'http_pid':args.http_pid,'helper_pid':args.helper_pid,
         'http_start':gate.process_start(args.http_pid,app),
         'helper_start':gate.process_start(args.helper_pid,helper),
         'app_dir':str(app_dir),'build_sha256':gate.digest(inner_raw),
         'http_sha256':gate.file_digest(app_dir/'server/server.py'),
         'helper_sha256':approved['deployment_files']['helpers/device-service.py'],
         'policy_sha256':approved['files']['app/server/production_gate.py']['sha256']}
    if args.http_pid==args.helper_pid or cfg['policy_sha256']!=approved['deployment_files']['helpers/production_gate.py']:
        raise ValueError('identity or policy mismatch')
    if args.use_ca:
        cfg['ca_sha256']=gate.digest(gate.trusted_bytes(gate.CA,1024*1024))
    if not gate.tls_valid(cfg):
        raise ValueError('origin TLS verification failed')
    return cfg


def main():
    p=argparse.ArgumentParser(description=__doc__)
    cmd=p.add_subparsers(dest='command',required=True)
    prepare=cmd.add_parser('prepare',help='print inert candidate; does not install')
    prepare.add_argument('--approved-build-info',type=Path,required=True)
    prepare.add_argument('--app-dir',type=Path,required=True)
    prepare.add_argument('--http-pid',type=int,required=True)
    prepare.add_argument('--helper-pid',type=int,required=True)
    prepare.add_argument('--origin',required=True)
    prepare.add_argument('--use-ca',action='store_true',help='use reviewed root-managed device-approval-ca.pem')
    prepare.add_argument('--http',action='store_true')
    prepare.add_argument('--helper',action='store_true')
    cmd.add_parser('status',help='validate root config and current bindings, no write')
    args=p.parse_args()
    if os.geteuid()!=0:
        p.exit(1,'root required\n')
    try:
        if args.command=='prepare':
            print(json.dumps(make_candidate(args),sort_keys=True,indent=2))
        else:
            cfg=gate.read_config()
            print(json.dumps({'http':cfg['http_enabled'],'helper':cfg['helper_enabled'],
                             'tls_verified':gate.tls_valid(cfg),
                             'binding_valid':True}))
    except (OSError,ValueError,TypeError,KeyError,IndexError,AttributeError,RecursionError):
        p.exit(1,'authorization unavailable or invalid; keep writes disabled\n')


if __name__=='__main__':
    main()
