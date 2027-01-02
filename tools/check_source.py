"""Compile Python and optionally check embedded JavaScript, without importing services."""
from pathlib import Path
import re
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
count = 0
for path in ROOT.rglob('*.py'):
    if any(part in {'.git', '.venv', 'venv'} for part in path.parts):
        continue
    compile(path.read_text(encoding='utf-8'), str(path), 'exec')
    count += 1
print(f'Python syntax: {count} files passed')

node = shutil.which('node')
if node:
    html = (ROOT / 'adapters/fnos/server/index.html').read_text(encoding='utf-8')
    for script in re.findall(r'<script>(.*?)</script>', html, flags=re.S):
        subprocess.run([node, '--check', '-'], input=script, text=True,
                       encoding='utf-8', check=True)
    print('Embedded JavaScript syntax: passed')
    for script in ('adapters/fnos/device/device-query.mjs', 'tests/upstream-device-cli.mjs',
                   'tests/upstream-device-admin.mjs', 'tests/upstream-device-recovery.mjs', 'tests/upstream-device-identity.mjs'):
        subprocess.run([node, '--check', str(ROOT / script)], check=True)
    for script in (ROOT / 'adapters/fnos/server').glob('*-ui/*.mjs'):
        subprocess.run([node, '--check', str(script)], check=True)
    for script in (ROOT / 'tests').glob('*-ui*.mjs'):
        subprocess.run([node, '--check', str(script)], check=True)
    print('Dashboard and device approval JavaScript syntax: passed')
else:
    print('Embedded JavaScript syntax: skipped (Node.js not installed)')
