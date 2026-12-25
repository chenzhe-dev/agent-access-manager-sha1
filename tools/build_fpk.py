"""Stage a reproducible fnOS package from an exact clean Git commit; fnpack signs it."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import tarfile
import sys

ROOT = Path(__file__).resolve().parents[1]
APP = 'codex-mobile-link'
CALLBACKS = ('main', 'install_init', 'install_callback', 'upgrade_init', 'upgrade_callback',
             'uninstall_init', 'uninstall_callback', 'config_init', 'config_callback')
PATCH = 'patches/codex-mobile/a6a8c7f-device-admin.patch'
UPSTREAM = 'a6a8c7fe61b016985848271ea0edb0fc83a80988'
PATCH_SHA = '63f806a2e071494db6dc5bfa471a72f9f05e67325afeaae154dbec0bdef9eb52'
FILES = {
    **{name: name for name in ('manifest', 'ICON.PNG', 'ICON_256.PNG', 'config/privilege', 'config/resource')},
    **{'cmd/'+name: 'cmd/'+name for name in CALLBACKS},
    **{'app/'+name: name for name in ('ui/config', 'ui/images/icon_64.png', 'ui/images/icon_128.png',
        'ui/images/icon_256.png', 'server/server.py', 'server/linkprobe.py', 'server/launch.py', 'server/index.html',
        *('server/device-ui/'+name+'.mjs' for name in ('api', 'model', 'view', 'controller')))},
}

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def stage(root, dest, commit, version=None):
    if not re.fullmatch(r'[a-f0-9]{40}', commit):
        raise ValueError('invalid source commit')
    if sha(root / PATCH) != PATCH_SHA:
        raise ValueError('upstream patch mismatch')
    dest.mkdir(mode=0o755)
    for output, source in FILES.items():
        src = root/'adapters/fnos'/source
        if not src.is_file() or src.is_symlink():
            raise ValueError('missing or unsafe package input: '+source)
        target = dest/output
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, target)
        target.chmod(0o755 if output.startswith('cmd/') else 0o644)
    manifest = dest/'manifest'
    fields = dict(line.split('=', 1) for line in manifest.read_text().splitlines() if line)
    if fields['appname'] != APP or fields['desktop_applaunchname'] != APP+'.Application':
        raise ValueError('manifest identity mismatch')
    if version:
        if not re.fullmatch(r'\d+\.\d+\.\d+(?:-\d+)?', version):
            raise ValueError('invalid version')
        fields['version']=version
        manifest.write_text(''.join(f'{k}={v}\n' for k,v in fields.items()))
    ui = json.loads((dest/'app/ui/config').read_text())['.url'][APP+'.Application']
    if ui['gatewayPrefix'] != '/app/'+APP or ui['gatewaySocket'] != 'link.sock' or ui['allUsers'] is not False:
        raise ValueError('gateway identity mismatch')
    if json.loads((dest/'config/privilege').read_text())['defaults']['run-as'] != 'package':
        raise ValueError('unexpected privilege')
    for name in ('LICENSE','NOTICE'):
        shutil.copyfile(root/name,dest/name)
        (dest/name).chmod(0o644)
    for directory in (p for p in dest.rglob('*') if p.is_dir()):
        directory.chmod(0o755)
    fingerprint = {'source_commit':commit, 'version':fields['version'], 'appname':APP,
        'upstream_commit':UPSTREAM, 'patch_sha256':PATCH_SHA,
        'dependencies':{'fnpack':'1.3.3','python':'3.9+','node':'24 (external helper)','systemd':'external helper'},
        'files':{p.relative_to(dest).as_posix():{'sha256':sha(p),'mode':oct(p.stat().st_mode & 0o777)}
                 for p in sorted(dest.rglob('*')) if p.is_file()}}
    provenance = dest/'app/build-info.json'
    provenance.write_text(json.dumps(fingerprint, sort_keys=True, indent=2)+'\n')
    provenance.chmod(0o644)
    return fingerprint

def verify_fpk(path, expected=None):
    # fnpack emits a tar archive with root callbacks and separately packed app.
    with tarfile.open(path, 'r:*') as archive:
        entries = {m.name.removeprefix('./'): m for m in archive.getmembers()}
        for name in CALLBACKS:
            item = entries['cmd/'+name]
            if not item.isfile() or item.mode & 0o777 != 0o755:
                raise ValueError('callback mode mismatch: '+name)
        for name in ('manifest','app.tgz','config/privilege','config/resource','ICON.PNG','ICON_256.PNG'):
            if not entries[name].isfile():
                raise ValueError('missing package member: '+name)
        with tarfile.open(fileobj=archive.extractfile(entries['app.tgz']), mode='r:*') as payload:
            members = {m.name.removeprefix('./'):m for m in payload.getmembers() if m.isfile()}
            if not ({p[4:] for p in FILES if p.startswith('app/')} | {'build-info.json'}) <= members.keys():
                raise ValueError('incomplete application payload')
            if expected is not None:
                if json.load(payload.extractfile(members['build-info.json'])) != expected:
                    raise ValueError('provenance mismatch')
                for name,meta in expected['files'].items():
                    # fnpack may rewrite manifest with platform-generated checksum fields.
                    if name=='manifest':
                        continue
                    member,container=(members[name[4:]],payload) if name.startswith('app/') else (entries[name],archive)
                    if hashlib.sha256(container.extractfile(member).read()).hexdigest()!=meta['sha256']:
                        raise ValueError('FPK input differs: '+name)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--version')
    parser.add_argument('--fnpack-sha256',help='reviewed SHA-256 of official fnpack 1.3.3 executable')
    parser.add_argument('--stage-only', action='store_true')
    signing=parser.add_mutually_exclusive_group()
    signing.add_argument('--unsigned-test', action='store_true')
    signing.add_argument('--signed', action='store_true')
    args=parser.parse_args()
    if not args.stage_only and not (args.unsigned_test or args.signed):
        parser.error('choose --unsigned-test or --signed explicitly')
    commit=subprocess.check_output(['git','-C',str(ROOT),'rev-parse','HEAD'], text=True).strip()
    if subprocess.check_output(['git','-C',str(ROOT),'status','--porcelain','--untracked-files=all'],text=True).strip():
        parser.error('build from a clean Git checkout')
    output=args.output.resolve()
    if output.exists():
        parser.error('output must not exist (prevents stale package)')
    with tempfile.TemporaryDirectory() as directory:
        work=Path(directory)
        # Build from tracked files, not ignored runtime data.
        raw=work/'source.tar'
        with raw.open('wb') as stream:
            subprocess.run(['git','-C',str(ROOT),'archive','HEAD'],stdout=stream,check=True)
        source=work/'source';source.mkdir()
        with tarfile.open(raw) as tar:
            # This is our reviewed local Git archive; reject links.
            if any(not (m.isfile() or m.isdir()) or Path(m.name).is_absolute() or '..' in Path(m.name).parts for m in tar.getmembers()):
                raise ValueError('unsafe Git archive')
            tar.extractall(source)
        package=work/APP
        info=stage(source,package,commit,args.version)
        if args.stage_only:
            shutil.copytree(package,output)
            print('Staging verified; no FPK created.')
            return
        fnpack=shutil.which('fnpack')
        if not fnpack:
            parser.error('fnpack 1.3.3 unavailable; use --stage-only')
        if not args.fnpack_sha256 or not re.fullmatch(r'[a-f0-9]{64}',args.fnpack_sha256) or sha(Path(fnpack))!=args.fnpack_sha256:
            parser.error('official fnpack executable fingerprint required and must match')
        subprocess.run([fnpack,'build',*(['--nosign'] if args.unsigned_test else [])],cwd=package,check=True)
        candidates=list(package.glob('*.fpk'))
        if len(candidates)!=1:
            raise ValueError('fnpack did not produce exactly one FPK')
        verify_fpk(candidates[0],info)
        output.mkdir()
        artifact=output/f'{APP}-{info["version"]}-{commit[:12]}.fpk'
        shutil.copyfile(candidates[0],artifact)
        (output/'SHA256SUMS').write_text(f'{sha(artifact)}  {artifact.name}\n')
        info['fnpack_sha256']=args.fnpack_sha256
        info['delivery']='unsigned-isolated-test' if args.unsigned_test else 'fnpack-signed-requested'
        (output/'build-info.json').write_text(json.dumps(info,indent=2,sort_keys=True)+'\n')
        print(artifact)
if __name__=='__main__':
    main()
