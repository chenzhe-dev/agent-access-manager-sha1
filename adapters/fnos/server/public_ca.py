"""Only a root-reviewed, fingerprint-pinned public root is downloadable."""
import hmac
import os
from pathlib import Path
import re
import ssl
import subprocess
from certificate_info import inspect, MAX_CERT
from production_gate import trusted_bytes

ROOT_FILE = Path('/etc/agent-access-manager/public-root-ca.cer')


def reviewed_root():
    pin=os.environ.get('AAM_PUBLIC_CA_SHA256')
    if not pin:
        return None, {'state':'not_configured'}
    if not re.fullmatch(r'[a-f0-9]{64}',pin):
        return None, {'state':'unavailable'}
    try:
        der, info=inspect(trusted_bytes(ROOT_FILE, MAX_CERT))
        if info['type']!='root_ca' or info['validity']!='valid' or not hmac.compare_digest(pin,info['sha256']):
            return None, {'state':'unavailable'}
        return der, {'state':'available','certificate':info}
    except (OSError,ValueError,ssl.SSLError,subprocess.SubprocessError,AttributeError,UnicodeError):
        return None, {'state':'unavailable'}
