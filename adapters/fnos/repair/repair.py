import http.client
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import stat
import subprocess
import tempfile
import time

from linkprobe import PORT, public_addresses, websocket_ready

IPV4 = os.environ.get('AAM_IPV4', '192.168.1.100')
CONFIG = Path(os.environ.get('AAM_CODEX_CONFIG', '/home/nas-codex/codex-mobile/codex.config.json'))
TLS_DIR = Path(os.environ.get('AAM_TLS_DIR', '/etc/codex-mobile-tls'))
CERT = TLS_DIR / 'cert.pem'
KEY = TLS_DIR / 'key.pem'
ISSUER = Path(os.environ.get('AAM_ISSUER_DIR', '/etc/agent-access-manager/ca'))
ORIGINS = 'CODEX_ALLOWED_ORIGINS'
GATEWAY = os.environ.get('AAM_GATEWAY_SERVICE', 'codex-mobile.service')
CONTAINER = os.environ.get('AAM_NGINX_CONTAINER', 'codex-mobile-https')
NGINX = os.environ.get('AAM_NGINX_CONFIG', '/etc/codex-mobile-tls/nginx.conf')


def run(*command, check=True):
    return subprocess.run(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                          timeout=12, check=check).returncode == 0


def openssl(*args, check=True):
    return run('/usr/bin/openssl', *args, check=check)


def reload_proxy():
    run('/usr/bin/docker', 'exec', CONTAINER, 'nginx', '-t', '-c', NGINX)
    run('/usr/bin/docker', 'exec', CONTAINER, 'nginx', '-s', 'reload', '-c', NGINX)


def restart_gateway():
    run('/usr/bin/systemctl', 'restart', GATEWAY)


def replace(path, data, mode, uid, gid):
    fd, filename = tempfile.mkstemp(dir=path.parent, prefix='.codex-ipv6-')
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data)
            os.fchmod(stream.fileno(), mode)
            os.fchown(stream.fileno(), uid, gid)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(filename, path)
    finally:
        Path(filename).unlink(missing_ok=True)


def read_config():
    with os.fdopen(os.open(CONFIG, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as f:
        metadata = os.fstat(f.fileno())
        if not stat.S_ISREG(metadata.st_mode) or metadata.st_size > 1024 * 1024:
            raise RuntimeError('Unexpected Codex configuration file')
        return f.read(1024 * 1024 + 1), metadata


def updated_origins(original, addresses):
    retained = []
    for origin in original.split(','):
        origin = origin.strip()
        ipv6 = re.fullmatch(rf'https://\[([0-9a-fA-F:]+)\]:{PORT}', origin)
        if ipv6 and ipaddress.IPv6Address(ipv6[1]).is_global:
            continue
        if origin:
            retained.append(origin)
    return ','.join(dict.fromkeys(retained + [f'https://[{addr}]:{PORT}' for addr in addresses]))


def verify_certificate(path, addresses):
    return all(openssl('verify', '-purpose', 'sslserver', '-verify_ip', address,
                       '-CAfile', ISSUER / 'original-cert.pem', path, check=False)
               for address in [IPV4, *addresses])


def issue(path, addresses):
    # Keep the current leaf key so publishing the certificate is one atomic rename.
    days = next((days for days in [180, 90, 30, 7, 1]
                 if openssl('x509', '-in', ISSUER / 'original-cert.pem',
                            '-checkend', str((days + 1) * 86400), '-noout', check=False)), 0)
    if not days:
        raise RuntimeError('Codex CA expires too soon to sign a certificate')
    ext = path.with_suffix('.ext')
    csr = path.with_suffix('.csr')
    san = ','.join(f'IP:{address}' for address in [IPV4, *addresses])
    ext.write_text('basicConstraints=critical,CA:FALSE\n'
                   'keyUsage=critical,digitalSignature,keyEncipherment\n'
                   'extendedKeyUsage=serverAuth\nsubjectKeyIdentifier=hash\n'
                   f'authorityKeyIdentifier=keyid,issuer\nsubjectAltName={san}\n')
    openssl('req', '-new', '-sha256', '-subj', '/CN=Codex Chat HTTPS',
            '-key', KEY, '-out', csr)
    openssl('x509', '-req', '-in', csr, '-CA', ISSUER / 'original-cert.pem',
            '-CAkey', ISSUER / 'original-key.pem', '-set_serial', '0x' + os.urandom(16).hex(),
            '-sha256', '-days', str(days), '-extfile', ext, '-out', path)
    if not verify_certificate(path, addresses):
        raise RuntimeError('Candidate certificate validation failed')


def reachable(addresses):
    for address in addresses:
        origin = f'https://[{address}]:{PORT}' if ':' in address else f'https://{address}:{PORT}'
        try:
            if not websocket_ready(address, origin):
                return False
        except (OSError, http.client.HTTPException):
            return False
    return True


def reconcile():
    addresses = public_addresses()
    if not addresses:
        print('No current public IPv6')
        return
    original, metadata = read_config()
    config = json.loads(original)
    new_origins = updated_origins(config[ORIGINS], addresses)
    change_origins = new_origins != config[ORIGINS]
    change_cert = not verify_certificate(CERT, addresses)
    if not (change_cert or change_origins):
        print('Certificate and origin list already current')
        return
    config[ORIGINS] = new_origins
    cert_original = CERT.read_bytes()
    cert_info = CERT.stat()
    with tempfile.TemporaryDirectory(prefix='codex-ipv6-', dir='/run') as directory:
        candidate = Path(directory) / 'candidate.pem'
        if change_cert:
            issue(candidate, addresses)
        cert_published = config_published = False
        try:
            if change_cert:
                replace(CERT, candidate.read_bytes(), 0o640, cert_info.st_uid, cert_info.st_gid)
                cert_published = True
                reload_proxy()
            if change_origins:
                serialized = (json.dumps(config, ensure_ascii=False, indent=2) + '\n').encode()
                replace(CONFIG, serialized, 0o600, metadata.st_uid, metadata.st_gid)
                config_published = True
                restart_gateway()
            for pause in (1, 2, 3):
                time.sleep(pause)
                if reachable([IPV4, *addresses]):
                    print(f'Verified IP SAN and WebSocket: certificate={change_cert}, origins={change_origins}')
                    return
            raise RuntimeError('WebSocket validation failed')
        except Exception:
            if cert_published:
                replace(CERT, cert_original, 0o640, cert_info.st_uid, cert_info.st_gid)
            if config_published:
                replace(CONFIG, original, 0o600, metadata.st_uid, metadata.st_gid)
            if cert_published:
                reload_proxy()
            if config_published:
                restart_gateway()
            raise


def main():
    # The socket is only a signal. No request bytes or paths influence the repair.
    with socket.socket(fileno=3) as listener:
        listener.setblocking(False)
        try:
            while True:
                connection, _ = listener.accept()
                connection.close()
        except BlockingIOError:
            pass
    marker = Path('/run/codex-mobile-link-repair.attempt')
    now = time.monotonic()
    if marker.exists() and now - float(marker.read_text()) < 45:
        print('Repair throttled')
        return
    marker.write_text(str(now))
    reconcile()


if __name__ == '__main__':
    try:
        main()
    except Exception:
        # Do not include config contents, command output or request data in logs.
        print('Repair failed; verify the reviewed certificate/config rollback state')
        raise SystemExit(1) from None
