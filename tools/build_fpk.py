"""Stage a reproducible fnOS package from an exact clean Git commit; fnpack signs it."""
import argparse
import hashlib
import json
import io
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import tarfile
import sys

from build_profiles import profile, stage_isolated, stage_deployment

ROOT = Path(__file__).resolve().parents[1]
APP = 'codex-mobile-link'
CALLBACKS = ('main', 'install_init', 'install_callback', 'upgrade_init', 'upgrade_callback',
             'uninstall_init', 'uninstall_callback', 'config_init', 'config_callback')
PATCH = 'patches/codex-mobile/a6a8c7f-device-admin.patch'
UPSTREAM = 'a6a8c7fe61b016985848271ea0edb0fc83a80988'
PATCH_SHA = '2c0bdee2d30b6aeef7a4e3e7c6b0545f4031c01026330f0ea47786f2360eaa2b'
FILES = {
    **{name: name for name in ('manifest', 'ICON.PNG', 'ICON_256.PNG', 'config/privilege', 'config/resource')},
    **{'cmd/'+name: 'cmd/'+name for name in CALLBACKS},
    **{'app/'+name: name for name in ('ui/config', 'ui/images/icon_64.png', 'ui/images/icon_128.png',
        'ui/images/icon_256.png', 'server/server.py', 'server/linkprobe.py', 'server/launch.py', 'server/production_gate.py', 'server/device_notes.py', 'server/host_network.py', 'server/network_monitor.py', 'server/agent_network.py', 'server/certificate_info.py', 'server/public_ca.py', 'server/certificate_service.py', 'server/index.html',
        *('server/certificate-ui/'+name+'.mjs' for name in ('api','view','alerts','controller')),
        *('server/network-ui/'+name+'.mjs' for name in ('api', 'model', 'view')),
        *('server/device-ui/'+name+'.mjs' for name in ('api', 'model', 'view', 'controller')),
        *('server/dashboard-ui/'+name for name in ('api.mjs', 'access-model.mjs', 'navigation.mjs', 'controller.mjs', 'style.css')))},
}

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def manifest_fields(raw):
    """fnpack 1.3.3 aligns '=' and adds checksum; no other semantic changes."""
    fields = {}
    for line in raw.decode('utf-8', errors='strict').splitlines():
        if not line.strip():
            continue
        key, sep, value = line.partition('=')
        key, value = key.strip(), value.strip()
        if not sep or not re.fullmatch(r'[a-z][a-z0-9_]*', key) or not value or key in fields:
            raise ValueError('invalid or duplicate manifest field: '+key)
        if any(ord(c) < 32 or ord(c) == 127 for c in value):
            raise ValueError('invalid manifest value: '+key)
        fields[key] = value
    return fields


def stage(root, dest, commit, version=None, build_profile='production'):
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
    fields = manifest_fields(manifest.read_bytes())
    if 'checksum' in fields:
        raise ValueError('source manifest must not contain generated checksum')
    if (fields['appname'] != APP or fields['desktop_applaunchname'] != APP+'.Application'
            or fields.get('platform') != 'x86' or fields.get('source') != 'thirdparty'
            or fields.get('desktop_uidir') != 'ui'):
        raise ValueError('manifest identity/platform mismatch')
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
    # fnpack 1.3.3 keeps root LICENSE but drops arbitrary root NOTICE.
    # Include both originals in the application payload; retain root LICENSE too.
    for name in ('LICENSE','NOTICE'):
        src = root/name
        if not src.is_file() or src.is_symlink() or not src.stat().st_size:
            raise ValueError('missing or unsafe license input: '+name)
        targets = [dest/'app'/name] + ([dest/name] if name == 'LICENSE' else [])
        for target in targets:
            shutil.copyfile(src,target)
            target.chmod(0o644)
    resources = profile(build_profile)
    if build_profile == 'isolated-test':
        stage_isolated(dest,resources)
        fields = manifest_fields(manifest.read_bytes())
        if fields['appname'] != resources['app'] or fields['desktop_applaunchname'] != resources['desktop']:
            raise ValueError('isolated manifest mismatch')
        ui = json.loads((dest/'app/ui/config').read_text())['.url'][resources['desktop']]
        if ui['gatewayPrefix'] != resources['gateway'] or ui['gatewaySocket'] != resources['http_socket'] or ui['allUsers'] is not False:
            raise ValueError('isolated gateway mismatch')
    for directory in (p for p in dest.rglob('*') if p.is_dir()):
        directory.chmod(0o755)
    fingerprint = {'source_commit':commit, 'version':fields['version'], 'appname':resources['app'], 'build_profile':resources,
        'upstream_commit':UPSTREAM, 'patch_sha256':PATCH_SHA,
        'dependencies':{'fnpack':'1.3.3','python':'3.9+','node':'24 (external helper)','systemd':'external helper'},
        'manifest_fields':fields,
        'files':{p.relative_to(dest).as_posix():{'sha256':sha(p),'mode':oct(p.stat().st_mode & 0o777)}
                 for p in sorted(dest.rglob('*')) if p.is_file()}}
    provenance = dest/'app/build-info.json'
    provenance.write_text(json.dumps(fingerprint, sort_keys=True, indent=2)+'\n')
    provenance.chmod(0o644)
    return fingerprint

def archive_members(archive):
    entries = {}
    for member in archive.getmembers():
        name = member.name.removeprefix('./')
        if name in ('', '.') and member.isdir():
            continue
        if (not name or Path(name).is_absolute() or '..' in Path(name).parts
                or not (member.isfile() or member.isdir()) or name in entries):
            raise ValueError('unsafe or duplicate package member: '+name)
        entries[name] = member
    return entries


def required_file(entries, name):
    member = entries.get(name)
    if member is None or not member.isfile():
        raise ValueError('missing package member: '+name)
    return member


def verify_fpk(path, expected=None):
    # Real fnpack 1.3.3 archive: root metadata, callbacks and nested app.tgz.
    # Treat MD5 as the vendor format checksum only; all input checks use SHA-256.
    with tarfile.open(path, 'r:*') as archive:
        entries = archive_members(archive)
        for name in CALLBACKS:
            item = required_file(entries, 'cmd/'+name)
            if item.mode & 0o7777 != 0o755:
                raise ValueError('callback mode mismatch: '+name)
        for name in ('manifest','app.tgz','config/privilege','config/resource','ICON.PNG','ICON_256.PNG','LICENSE'):
            required_file(entries, name)
        raw_manifest = archive.extractfile(entries['manifest']).read()
        fields = manifest_fields(raw_manifest)
        payload_bytes = archive.extractfile(entries['app.tgz']).read()
        checksum = fields.pop('checksum', None)
        if checksum != hashlib.md5(payload_bytes).hexdigest():
            raise ValueError('manifest checksum missing or does not match app.tgz')
        with tarfile.open(fileobj=io.BytesIO(payload_bytes), mode='r:*') as payload:
            members = archive_members(payload)
            needed = ({p[4:] for p in FILES if p.startswith('app/')}
                      | {'build-info.json', 'LICENSE', 'NOTICE'})
            for name in needed:
                required_file(members, name)
            provenance = json.load(payload.extractfile(members['build-info.json']))
            if expected is None:
                expected = provenance
            if provenance != expected:
                raise ValueError('provenance mismatch')
            if fields != expected.get('manifest_fields'):
                raise ValueError('manifest metadata mismatch')
            for name, meta in expected['files'].items():
                if name == 'manifest':
                    continue  # exact source hash is recorded; all semantic fields checked above
                if name.startswith('app/'):
                    member, container = required_file(members, name[4:]), payload
                else:
                    member, container = required_file(entries, name), archive
                if (hashlib.sha256(container.extractfile(member).read()).hexdigest() != meta['sha256']
                        or member.mode & 0o7777 != int(meta['mode'], 8)):
                    raise ValueError('FPK input differs: '+name)
            # fnpack 1.3.3 also copies root config into app.tgz. Do not allow
            # divergent privilege/resource files or unrecorded executable payload.
            for name in ('config/privilege','config/resource'):
                if name in members:
                    if (payload.extractfile(required_file(members,name)).read()
                            != archive.extractfile(entries[name]).read()
                            or members[name].mode & 0o7777 != entries[name].mode & 0o7777):
                        raise ValueError('FPK config differs: '+name)
            allowed_root = {name for name in expected['files'] if not name.startswith('app/')} | {'app.tgz'}
            if any(m.isfile() and n not in allowed_root for n,m in entries.items()):
                raise ValueError('unexpected root package member (unverified signing format)')
            if entries['manifest'].mode & 0o7777 != 0o644 or members['build-info.json'].mode & 0o7777 != 0o644:
                raise ValueError('manifest or provenance mode mismatch')
            allowed = {name[4:] for name in expected['files'] if name.startswith('app/')}
            allowed |= {'build-info.json','config/privilege','config/resource'}
            if any(m.isfile() and n not in allowed for n,m in members.items()):
                raise ValueError('unexpected application payload member')
    return {'manifest_sha256':hashlib.sha256(raw_manifest).hexdigest(),
            'app_tgz_sha256':hashlib.sha256(payload_bytes).hexdigest(),
            'fnpack_payload_checksum':checksum}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--version')
    parser.add_argument('--profile', choices=('production','isolated-test'), default='production')
    parser.add_argument('--source-archive', type=Path, help='reviewed git archive tar(.gz), with embedded commit')
    parser.add_argument('--source-archive-sha256', help='independently reviewed source archive SHA-256')
    parser.add_argument('--fnpack-sha256',help='reviewed SHA-256 of official fnpack 1.3.3 executable')
    parser.add_argument('--stage-only', action='store_true')
    signing=parser.add_mutually_exclusive_group()
    signing.add_argument('--unsigned-test', action='store_true')
    signing.add_argument('--signed', action='store_true')
    args=parser.parse_args()
    if not args.stage_only and not (args.unsigned_test or args.signed):
        parser.error('choose --unsigned-test or --signed explicitly')
    resources=profile(args.profile)
    if args.signed and args.profile != 'production':
        parser.error('isolated package is not a release candidate')
    if bool(args.source_archive) != bool(args.source_archive_sha256):
        parser.error('source archive requires independently reviewed SHA-256')
    if not args.source_archive:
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
        if args.source_archive:
            shutil.copyfile(args.source_archive,raw)
            if sha(raw) != args.source_archive_sha256:
                raise ValueError('source archive fingerprint mismatch')
        else:
            with raw.open('wb') as stream:
                subprocess.run(['git','-C',str(ROOT),'archive','HEAD'],stdout=stream,check=True)
        source=work/'source';source.mkdir()
        with tarfile.open(raw, 'r:*') as tar:
            entries=archive_members(tar)
            if args.source_archive:
                commit=tar.pax_headers.get('comment','')
                if not re.fullmatch(r'[a-f0-9]{40}',commit):
                    raise ValueError('source archive lacks git commit provenance')
            tar.extractall(source)
        # Support git archive with optional single top-level prefix (as on GitHub).
        if not (source/'adapters').is_dir():
            children=list(source.iterdir())
            if len(children)==1 and children[0].is_dir():
                source=children[0]
        # The source code used to run the build must itself match the archived version.
        for name in ('tools/build_fpk.py','tools/build_profiles.py'):
            if sha(ROOT/name)!=sha(source/name):
                raise ValueError('builder differs from source archive: '+name)
        package=work/resources['app']
        info=stage(source,package,commit,args.version,args.profile)
        deployment=work/'deployment'
        stage_deployment(source,deployment,resources)
        info_deployment={p.relative_to(deployment).as_posix():sha(p)
                         for p in sorted(deployment.rglob('*')) if p.is_file()}
        if args.stage_only:
            shutil.copytree(package,output)
            shutil.copytree(deployment,output/'deployment')
            (output/'deployment/SHA256SUMS').write_text(''.join(f'{digest}  {name}\n' for name,digest in info_deployment.items()))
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
        final_fingerprints=verify_fpk(candidates[0],info)
        output.mkdir()
        artifact=output/f'{resources["app"]}-{info["version"]}-{commit[:12]}{"-UNSIGNED-TEST" if args.unsigned_test else ""}.fpk'
        shutil.copyfile(candidates[0],artifact)
        (output/'SHA256SUMS').write_text(f'{sha(artifact)}  {artifact.name}\n')
        shutil.copytree(deployment,output/'deployment')
        (output/'deployment/SHA256SUMS').write_text(''.join(f'{digest}  {name}\n' for name,digest in info_deployment.items()))
        info['deployment_files']=info_deployment
        if args.source_archive:
            info['source_archive_sha256']=args.source_archive_sha256
        info.update(final_fingerprints)
        info['fnpack_sha256']=args.fnpack_sha256
        info['delivery']='unsigned-isolated-test' if args.unsigned_test else 'fnpack-signed-requested'
        (output/'build-info.json').write_text(json.dumps(info,indent=2,sort_keys=True)+'\n')
        print(artifact)
if __name__=='__main__':
    main()
