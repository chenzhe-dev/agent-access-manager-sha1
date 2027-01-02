"""Codex Mobile access adapter; probe only current local public candidates.

The result is a NAS-originated TCP/TLS/HTTP/WebSocket upgrade check, never
external reachability or an authenticated Socket.IO session.
"""
import base64
import hashlib
import http.client
import io
import ipaddress
import os
import re
import socket
import ssl
import time

BUDGET = 7.0
MAX_TARGETS = 3
STAGES = ('tcp', 'tls', 'https', 'websocket')


def service_config():
    try:
        port = int(os.environ.get('AAM_PORT', '3443'))
        if not 1 <= port <= 65535:
            raise ValueError
    except ValueError:
        port = None
    return {'service': 'Codex Mobile', 'scheme': 'https', 'port': port,
            'target': 'interface_ipv6_candidates'}


def context():
    # Reuse the established DER CA trust configuration. Never disable CA/SAN
    # verification or follow redirects. Import only after port validation.
    from linkprobe import tls_context
    return tls_context()


def stage(status, reason=None):
    return {'status': status, 'reason': reason}


def remaining(deadline):
    wait = deadline - time.monotonic()
    if wait <= 0:
        raise TimeoutError
    return min(2.0, wait)


def probe(address, port, deadline, make_context=context):
    result = {name: stage('unknown') for name in STAGES}
    current = 'tcp'
    raw = wrapped = None
    try:
        raw = socket.create_connection((address, port), timeout=remaining(deadline))
        result['tcp'] = stage('normal')
        current = 'tls'
        try:
            ctx = make_context()
        except (OSError, ValueError):
            result[current] = stage('unknown', 'trust_unavailable')
            return result
        # Explicitly enforce verification even if a future context provider changes.
        if ctx.verify_mode != ssl.CERT_REQUIRED or not ctx.check_hostname:
            result[current] = stage('unknown', 'trust_unavailable')
            return result
        raw.settimeout(remaining(deadline))
        wrapped = ctx.wrap_socket(raw, server_hostname=address)
        result['tls'] = stage('normal')
        current = 'https'
        key = base64.b64encode(os.urandom(16)).decode('ascii')
        expected = base64.b64encode(hashlib.sha1((key+'258EAFA5-E914-47DA-95CA-C5AB0DC85B11').encode()).digest()).decode()
        origin = f'https://[{address}]' + (f':{port}' if port != 443 else '')
        request = (f'GET /socket.io/?EIO=4&transport=websocket HTTP/1.1\r\nHost: [{address}]:{port}\r\n'
                   f'Origin: {origin}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n'
                   f'Sec-WebSocket-Version: 13\r\nSec-WebSocket-Key: {key}\r\n\r\n')
        wrapped.settimeout(remaining(deadline))
        wrapped.sendall(request.encode('ascii'))
        header = bytearray()
        while b'\r\n\r\n' not in header:
            if len(header) >= 16384:
                raise ValueError('oversized HTTP headers')
            wrapped.settimeout(remaining(deadline))
            chunk = wrapped.recv(min(4096, 16384-len(header)))
            if not chunk:
                raise ValueError('incomplete HTTP headers')
            header.extend(chunk)
        first, rest = bytes(header).split(b'\r\n', 1)
        match = re.fullmatch(rb'HTTP/1\.[01] ([1-5][0-9]{2})(?: [^\r\n]*)?', first)
        if not match:
            raise ValueError('invalid HTTP response')
        headers = http.client.parse_headers(io.BytesIO(rest.split(b'\r\n\r\n',1)[0]+b'\r\n\r\n'))
        result['https'] = stage('normal')
        current = 'websocket'
        ok = (match[1] == b'101' and headers.get_all('Sec-WebSocket-Accept') == [expected]
              and [v.lower() for v in headers.get_all('Upgrade',[])] == ['websocket']
              and 'upgrade' in {part.strip().lower() for value in headers.get_all('Connection',[]) for part in value.split(',')})
        result[current] = stage('normal') if ok else stage('abnormal', 'websocket_rejected')
    except ssl.SSLCertVerificationError:
        result[current] = stage('abnormal', 'certificate_verification_failed')
    except TimeoutError:
        result[current] = stage('abnormal', 'timeout')
    except ssl.SSLError:
        result[current] = stage('abnormal', 'tls_failed')
    except (OSError, ValueError, http.client.HTTPException):
        result[current] = stage('abnormal', {'tcp':'connection_failed','tls':'tls_failed','https':'http_failed','websocket':'websocket_rejected'}[current])
    finally:
        if wrapped is not None:
            wrapped.close()
        if raw is not None:
            raw.close()
    return result


def diagnose(sample, reveal=False, check=probe, clock=lambda:int(time.time()*1000)):
    config = service_config()
    port = config['port']
    addresses = sample['candidates'] if sample['state']=='normal' else []
    best = {name:stage('unknown') for name in STAGES}
    selected = None
    attempted = 0
    certificate_failures = 0
    unready = 0
    if port is None:
        best = {name:stage('not_configured','port_not_configured') for name in STAGES}
    elif sample['state'] == 'normal' and addresses:
        # Only vetted local addresses, in deterministic order. Never probe any
        # address from the HTTP request, DNS, raw Origin, or forwarded headers.
        deadline = time.monotonic()+BUDGET
        for address in addresses[:MAX_TARGETS]:
            if time.monotonic() >= deadline:
                break
            try:
                ip = ipaddress.IPv6Address(address)
            except ValueError:
                continue
            if not (ip.is_global and ip in ipaddress.IPv6Network('2000::/3')):
                continue
            result = check(address, port, deadline)
            attempted += 1
            certificate_failures += result["tls"]["reason"] == "certificate_verification_failed"
            unready += not all(s["status"] == "normal" for s in result.values())
            rank = lambda stages: sum(s['status']=='normal' for s in stages.values())
            if selected is None or rank(result)>rank(best):
                best, selected = result, address
            if all(s['status']=='normal' for s in result.values()):
                break
    address_status = ('normal' if addresses else 'abnormal') if sample['state']=='normal' else sample['state']
    ready = selected is not None and all(s['status']=='normal' for s in best.values())
    report = {'ready':ready,'checkedAt':clock(),'scope':'nas_local','service':config,
              'address':stage(address_status, 'no_candidate' if address_status=='abnormal' and sample['state']=='normal' else sample['reason']),
              'stages':best,'attempted':attempted,'certificateFailures':certificate_failures,'unreadyTargets':unready,'candidateCount':len(addresses) if sample['state']=='normal' else None,
              'repairable':bool(port and addresses and not ready)}
    if ready and reveal:
        report['url'] = f'https://[{selected}]:{port}/'
    return report
