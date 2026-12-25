"""Prepare an isolated source-only Codex Mobile tree, never modify the input checkout."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tarfile
import tempfile
import shutil

from build_fpk import ROOT, PATCH, PATCH_SHA, UPSTREAM, sha

TREE = '2f4f13b9119a1cdfdbcd22d725f973cea67d74ae'

def git(repo, *args):
    return subprocess.check_output(['git','-C',str(repo),*args],text=True).strip()

def snapshot(directory):
    return {p.relative_to(directory).as_posix():sha(p) for p in sorted(directory.rglob('*')) if p.is_file()}

def prepare(repo, output, allow_verified_tree=False):
    repo=repo.resolve()
    output=output.resolve()
    if output==repo or repo in output.parents or output in repo.parents:
        raise ValueError('candidate must be outside input checkout')
    if git(repo,'rev-parse','HEAD^{tree}') != TREE or (git(repo,'rev-parse','HEAD') != UPSTREAM and not allow_verified_tree):
        raise ValueError('fixed upstream commit/tree mismatch')
    patch=ROOT/PATCH
    if sha(patch)!=PATCH_SHA:
        raise ValueError('patch SHA-256 mismatch')
    with tempfile.TemporaryDirectory() as d:
        temp=Path(d)
        archive=temp/'source.tar'
        with archive.open('wb') as stream:
            subprocess.run(['git','-C',str(repo),'archive','HEAD'],stdout=stream,check=True)
        work=temp/'source';work.mkdir()
        with tarfile.open(archive) as tar:
            if any(not (m.isfile() or m.isdir()) or Path(m.name).is_absolute() or '..' in Path(m.name).parts for m in tar.getmembers()):
                raise ValueError('unsafe upstream archive')
            tar.extractall(work)
        before=snapshot(work)
        for args in (('apply','--check'),('apply',)):
            subprocess.run(['git',*args,str(patch)],cwd=work,check=True)
        after=snapshot(work)
        subprocess.run(['git','apply','--reverse','--check',str(patch)],cwd=work,check=True)
        # Verify reverse reproduces original bytes, including removed additions.
        subprocess.run(['git','apply','--reverse',str(patch)],cwd=work,check=True)
        if snapshot(work)!=before:
            raise ValueError('patch reverse differs from original')
        subprocess.run(['git','apply',str(patch)],cwd=work,check=True)
        if snapshot(work)!=after:
            raise ValueError('patch repeat differs')
        meta={'upstream_commit':UPSTREAM,'input_commit':git(repo,'rev-parse','HEAD'),'tree':TREE,
              'patch_sha256':PATCH_SHA,'changed':{k:{'before':before.get(k),'after':after.get(k)}
                  for k in sorted(before.keys()|after.keys()) if before.get(k)!=after.get(k)},
              'package_lock_sha256':after['package-lock.json']}
        (work/'AAM-PATCH-PROVENANCE.json').write_text(json.dumps(meta,sort_keys=True,indent=2)+'\n')
        if output.exists():
            if output.is_symlink() or any(p.is_symlink() for p in output.rglob('*')) or snapshot(output)!=snapshot(work):
                raise ValueError('existing output differs; do not overwrite')
            return meta
        shutil.copytree(work,output)
        return meta

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('checkout',type=Path);p.add_argument('output',type=Path)
    p.add_argument('--allow-verified-tree',action='store_true',help='explicitly accept locally reconstructed identical pinned tree')
    a=p.parse_args()
    try:
        m=prepare(a.checkout,a.output,a.allow_verified_tree)
        print('Verified candidate:',m['tree'],m['patch_sha256'])
    except (ValueError,OSError,subprocess.SubprocessError):
        p.exit(1,'Upstream preparation failed; input unchanged. Check commit, tree, patch and output.\n')
