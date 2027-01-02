"""Start the packaged gateway with root-owned settings; TEST_WRITES remains disabled in packaged apps."""
import os
from pathlib import Path
import re
import stat
import sys

SETTINGS = Path('/etc/agent-access-manager/settings.env')
ALLOWED = {'AAM_ADMIN_UID','AAM_INTERFACE','AAM_PORT','AAM_CA_FILE','AAM_CODEX_CONFIG',
           'AAM_IPV4','AAM_TLS_DIR','AAM_ISSUER_DIR','AAM_GATEWAY_SERVICE','AAM_NGINX_CONTAINER',
           'AAM_NGINX_CONFIG','AAM_FNOS_HTTPS_ORIGIN','AAM_PUBLIC_CA_SHA256','AAM_DEVICE_ADMIN_ORIGIN','AAM_DEVICE_ADMIN_MODE','AAM_DEVICE_ADMIN_TEST_WRITES'}

def trusted(path):
    for part in [path, *path.parents]:
        info=part.lstat()
        expected=stat.S_ISREG if part==path else stat.S_ISDIR
        if not expected(info.st_mode) or info.st_uid!=0 or info.st_mode & 0o022:
            raise ValueError('unsafe deployment settings path')

def parse(text):
    out={}
    for line in text.splitlines():
        line=line.strip()
        if not line or line.startswith('#'):
            continue
        key, sep, value=line.partition('=')
        if not sep or key not in ALLOWED or key in out or not re.fullmatch(r'[A-Za-z0-9_./:\[\]-]+',value):
            raise ValueError('invalid deployment setting')
        out[key]=value
    if out.get('AAM_DEVICE_ADMIN_TEST_WRITES','0')!='0':
        raise ValueError('package cannot enable writes')
    return out

def main():
    env={k:v for k,v in os.environ.items() if not k.startswith(('AAM_','PYTHON','LD_'))}
    if SETTINGS.exists() or SETTINGS.is_symlink():
        trusted(SETTINGS)
        env.update(parse(SETTINGS.read_text()))
    env['AAM_DEVICE_ADMIN_TEST_WRITES']='0'
    server=str(Path(__file__).with_name('server.py'))
    os.execve('/usr/bin/python3',['/usr/bin/python3','-E','-s',server,sys.argv[1]],env)

if __name__=='__main__':
    try:
        main()
    except (OSError,ValueError):
        print('AAM startup failed: unsafe or invalid deployment settings',file=sys.stderr)
        sys.exit(1)
