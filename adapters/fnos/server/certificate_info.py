"""Bounded, public X.509 inspection. Never store imported data or alter trust."""
import base64
import binascii
import hashlib
import ipaddress
import math
import os
from pathlib import Path
import re
import ssl
import select
import subprocess
import tempfile
import time
import unicodedata

MAX_CERT = 65536
PEM = re.compile(rb'-----BEGIN CERTIFICATE-----\r?\n([A-Za-z0-9+/=\r\n]+)-----END CERTIFICATE-----')
OPENSSL = '/usr/bin/openssl'


def openssl(args, data=b'', timeout=3):
    # No shell, user arguments, inherited OpenSSL config or diagnostic logging.
    deadline=time.monotonic()+timeout
    # An untrusted peer can send excessive handshake output. Enforce the
    # limit while reading, not after buffering an arbitrary amount of data.
    with tempfile.TemporaryFile() as source:
        source.write(data)
        source.seek(0)
        with subprocess.Popen([OPENSSL,*args],stdin=source,stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL,
                              env={'PATH':'/usr/bin:/bin','LC_ALL':'C'}) as proc:
            output=bytearray()
            try:
                while True:
                    wait=deadline-time.monotonic()
                    if wait<=0 or not select.select([proc.stdout],[],[],wait)[0]:
                        raise subprocess.TimeoutExpired(OPENSSL,timeout)
                    chunk=os.read(proc.stdout.fileno(),8192)
                    if not chunk:
                        break
                    output.extend(chunk)
                    if len(output)>512*1024:
                        raise ValueError('oversized certificate output')
                code=proc.wait(timeout=max(0.01,deadline-time.monotonic()))
                return subprocess.CompletedProcess([OPENSSL,*args],code,bytes(output))
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()


def canonical(data):
    if not isinstance(data, bytes) or not 0 < len(data) <= MAX_CERT:
        raise ValueError('invalid certificate size')
    if data.lstrip().startswith(b'-----'):
        match = PEM.fullmatch(data.strip())
        if not match:
            raise ValueError('only one public certificate is accepted')
        try:
            der = base64.b64decode(re.sub(rb'\s+', b'', match[1]), validate=True)
        except binascii.Error as exc:
            raise ValueError('invalid PEM') from exc
    else:
        der = data
    # x509 accepts trailing DER bytes; canonical round-trip rejects them.
    result = openssl(['x509','-inform','DER','-outform','DER'], der)
    if result.returncode or result.stdout != der:
        raise ValueError('invalid or noncanonical X.509 certificate')
    return der


def pem(der):
    return ssl.DER_cert_to_PEM_cert(der).encode('ascii')


def inspect(data, now=None):
    der = canonical(data)
    current = time.time() if now is None else now
    # CPython's OpenSSL-backed certificate decoder preserves SAN boundaries,
    # unlike splitting openssl's human-readable extension output.
    with tempfile.TemporaryDirectory(prefix='aam-public-x509-') as tmp:
        path = Path(tmp)/'certificate.pem'
        path.write_bytes(pem(der))
        decoded = ssl._ssl._test_decode_cert(str(path))
        ext = openssl(['x509','-inform','DER','-noout','-ext','basicConstraints,keyUsage,extendedKeyUsage'], der)
        if ext.returncode:
            raise ValueError('certificate extensions unavailable')
        lines = ext.stdout.decode('utf-8', 'strict').splitlines()
        def extension(name):
            for i, line in enumerate(lines[:-1]):
                if line.strip() in ('X509v3 '+name+':','X509v3 '+name+': critical'):
                    return lines[i+1].strip()
            return None
        basic = extension('Basic Constraints')
        usage = extension('Key Usage')
        eku = extension('Extended Key Usage')
        ca = bool(basic and re.fullmatch(r'CA:TRUE(?:, pathlen:[0-9]+)?', basic))
        can_sign = usage is None or 'Certificate Sign' in usage.split(', ')
        issuer = decoded['issuer']
        subject = decoded['subject']
        root = ca and can_sign and issuer==subject and openssl(
            ['verify','-trusted',str(path),'-check_ss_sig','-no_check_time',str(path)]).returncode==0
    start = ssl.cert_time_to_seconds(decoded['notBefore'])
    end = ssl.cert_time_to_seconds(decoded['notAfter'])
    if end < start:
        raise ValueError('invalid validity interval')
    validity = 'not_yet_valid' if current < start else 'expired' if current >= end else 'valid'
    sans = {'ipv4':[], 'ipv6':[], 'dns':[]}
    for kind, value in decoded.get('subjectAltName', ()):
        if kind=='IP Address':
            try:
                ip = ipaddress.ip_address(value)
            except ValueError:
                continue
            sans['ipv'+str(ip.version)].append(ip.compressed)
        elif kind=='DNS' and isinstance(value,str) and len(value)<=253 and re.fullmatch(r'(?:\*\.)?[A-Za-z0-9.-]+',value):
            sans['dns'].append(value)
    def name(value):
        # Structured name values are displayed as plain text only.
        text=', '.join(key+'='+val for group in value for key,val in group)
        return ''.join(ch if not unicodedata.category(ch).startswith('C') else '�' for ch in text)[:4096]
    return der, {'subject':name(subject),'issuer':name(issuer),
                 'type':'root_ca' if root else 'ca' if ca else 'leaf',
                 'notBefore':int(start*1000),'notAfter':int(end*1000),
                 'daysRemaining':math.ceil((end-current)/86400),
                 'validity':validity,'sha256':hashlib.sha256(der).hexdigest(),
                 'san':sans,'keyUsage':usage,'extendedKeyUsage':eku,
                 'serverAuth':not ca and (usage is None or any(k in usage.split(', ') for k in ('Digital Signature','Key Encipherment','Key Agreement'))) and (eku is None or 'TLS Web Server Authentication' in eku.split(', ') or 'Any Extended Key Usage' in eku.split(', '))}


def san_matches(info, host):
    if not host:
        return None
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        name = host.lower().rstrip('.')
        for pattern in info['san']['dns']:
            pattern = pattern.lower().rstrip('.')
            if pattern == name or (pattern.startswith('*.') and pattern.count('*')==1
                                   and name.count('.')==pattern.count('.')
                                   and name.partition('.')[2]==pattern[2:]):
                return True
        return False
    return ip.compressed in info['san']['ipv'+str(ip.version)]


def verify_chain(leaf, chain, trust=None):
    """Verify the presented chain for TLS server use, separately from SAN."""
    with tempfile.TemporaryDirectory(prefix='aam-public-chain-') as tmp:
        p=Path(tmp)
        (p/'leaf.pem').write_bytes(pem(leaf))
        args=['verify','-purpose','sslserver']
        if chain:
            (p/'chain.pem').write_bytes(b''.join(pem(c) for c in chain))
            args += ['-untrusted',str(p/'chain.pem')]
        if trust is not None:
            (p/'trust.pem').write_bytes(pem(trust))
            args += ['-trusted',str(p/'trust.pem')]
        result=openssl(args+[str(p/'leaf.pem')])
        return 'verified' if result.returncode==0 else 'failed'
