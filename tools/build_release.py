"""Build versioned source and inert production deployment archives from clean HEAD."""
import argparse
import gzip
import json
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile

from build_fpk import ROOT, UPSTREAM, PATCH_SHA, PATCH, manifest_fields, sha, archive_members


def git(*args):
    return subprocess.check_output(['git','-C',str(ROOT),*args],text=True).strip()


def build(version,output):
    if not version or not all(p.isdecimal() for p in version.split('.')) or len(version.split('.'))!=3:
        raise ValueError('expected numeric version')
    if git('status','--porcelain','--untracked-files=all'):
        raise ValueError('build from clean Git checkout')
    commit=git('rev-parse','HEAD')
    fields=manifest_fields((ROOT/'adapters/fnos/manifest').read_bytes())
    if fields['version']!=version or fields['appname']!='codex-mobile-link':
        raise ValueError('release version or identity mismatch')
    if sha(ROOT/PATCH)!=PATCH_SHA:
        raise ValueError('patch SHA mismatch')
    output=output.resolve()
    if output.exists() or ROOT in output.parents:
        raise ValueError('new output directory must be outside source checkout')
    output.mkdir(parents=True)
    source=output/f'agent-access-manager-v{version}-source.tar.gz'
    bundle=output/f'agent-access-manager-v{version}-deployment.tar.gz'
    subprocess.run(['git','-C',str(ROOT),'archive','--format=tar.gz','--output='+str(source),'HEAD'],check=True)
    with tempfile.TemporaryDirectory() as d:
        temp=Path(d)
        unpack=temp/'source'
        unpack.mkdir()
        with tarfile.open(source,'r:*') as tf:
            members=archive_members(tf)
            if tf.pax_headers.get('comment')!=commit:
                raise ValueError('source archive commit differs')
            expected=set(git('ls-tree','-r','--name-only','HEAD').splitlines())
            if {n for n,m in members.items() if m.isfile()}!=expected:
                raise ValueError('incomplete source archive')
            tf.extractall(unpack)
        for name in ('LICENSE','NOTICE','patches/codex-mobile/LICENSE'):
            if not (unpack/name).stat().st_size:
                raise ValueError('missing license')
        # Independently execute the standard builder from checkout and extracted
        # archive, then compare every file byte/mode and provenance.
        def stage(root,path,profile,archive=False):
            cmd=['python3',str(root/'tools/build_fpk.py'),'--profile',profile,'--version',version,
                 '--stage-only','--output',str(path)]
            if archive:
                cmd+=['--source-archive',str(source),'--source-archive-sha256',sha(source)]
            subprocess.run(cmd,cwd=root,check=True)
        def tree(path):
            return {p.relative_to(path).as_posix():(sha(p),p.stat().st_mode&0o777)
                    for p in path.rglob('*') if p.is_file()}
        for profile in ('production','isolated-test'):
            first=temp/(profile+'-checkout')
            second=temp/(profile+'-archive')
            stage(ROOT,first,profile)
            stage(unpack,second,profile,True)
            if tree(first)!=tree(second):
                raise ValueError('checkout/archive stage mismatch: '+profile)
        deploy=temp/'production-archive'/'deployment'
        for name in ('helpers/production_gate_config.py','helpers/device-service.py','helpers/device-query.mjs',
                     'helpers/token-server.py','helpers/production_gate.py','systemd/codex-mobile-link-authorization.service',
                     'systemd/codex-mobile-link-authorization.timer'):
            if not (deploy/name).is_file():
                raise ValueError('missing release deployment file: '+name)
        if "PROTOCOL = 'aam-device-admin/3'" not in (deploy/'helpers/device-service.py').read_text():
            raise ValueError('unexpected management protocol')
        (deploy/'release-info.json').write_text(json.dumps({'source_commit':commit,'version':version,
            'appname':fields['appname'],'upstream_commit':UPSTREAM,'patch_sha256':PATCH_SHA,
            'management_protocol':'aam-device-admin/3','source_archive_sha256':sha(source),
            'build_profile':'production'},sort_keys=True,indent=2)+'\n')
        for src,name in (('LICENSE','LICENSE'),('NOTICE','NOTICE'),('patches/codex-mobile/LICENSE','codex-mobile-LICENSE')):
            shutil.copyfile(unpack/src,deploy/name)
        (deploy/'SHA256SUMS').write_text(''.join(f'{sha(p)}  {p.relative_to(deploy).as_posix()}\n'
            for p in sorted(deploy.rglob('*')) if p.is_file() and p.name!='SHA256SUMS'))
        subprocess.run(['sha256sum','-c','SHA256SUMS'],cwd=deploy,check=True)
        # Stable metadata for the deployment tar. No host paths, user IDs,
        # secrets, package data or installed service files are included.
        epoch=int(git('show','-s','--format=%ct','HEAD'))
        def normalize(m):
            m.uid=m.gid=0;m.uname=m.gname='root';m.mtime=epoch
            return m
        with bundle.open('wb') as raw, gzip.GzipFile(filename='',fileobj=raw,mode='wb',mtime=epoch) as gz, tarfile.open(fileobj=gz,mode='w',format=tarfile.PAX_FORMAT) as tf:
            tf.add(deploy,arcname='deployment',filter=normalize)
        verify=temp/'verify'
        verify.mkdir()
        with tarfile.open(bundle,'r:*') as tf:
            archive_members(tf)
            tf.extractall(verify)
        if tree(verify/'deployment')!=tree(deploy):
            raise ValueError('deployment archive content mismatch')
    (output/'SHA256SUMS').write_text(''.join(f'{sha(p)}  {p.name}\n' for p in sorted((source,bundle))))
    subprocess.run(['sha256sum','-c','SHA256SUMS'],cwd=output,check=True)
    print('Release source and deployment verified:',commit)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--version',required=True)
    parser.add_argument('--output',required=True,type=Path)
    args=parser.parse_args()
    build(args.version,args.output)
