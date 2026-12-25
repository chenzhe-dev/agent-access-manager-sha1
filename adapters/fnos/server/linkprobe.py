import base64
import hashlib
import http.client
import ipaddress
import json
import os
from pathlib import Path
import ssl
import subprocess

PORT = int(os.environ.get('AAM_PORT', '3443'))
def tls_context():
    ca = ssl.DER_cert_to_PEM_cert(Path(os.environ.get('AAM_CA_FILE', str(Path(__file__).with_name('codex-ca.cer')))).read_bytes())
    return ssl.create_default_context(cadata=ca)


def public_addresses():
    output = subprocess.check_output(
        ['/usr/bin/ip', '-j', '-6', 'addr', 'show', 'dev', os.environ.get('AAM_INTERFACE', 'eno1-ovs'), 'scope', 'global'],
        timeout=2,
    )
    addresses = []
    for interface in json.loads(output):
        for item in interface['addr_info']:
            if 'local' not in item or any(item.get(flag) for flag in (
                'temporary', 'deprecated', 'tentative', 'dadfailed',
            )):
                continue
            address = ipaddress.IPv6Address(item['local'])
            if address.is_global and item.get('preferred_life_time', 0):
                addresses.append(address.compressed)
    return list(dict.fromkeys(addresses))[:3]


def websocket_ready(address, origin):
    key = base64.b64encode(os.urandom(16)).decode()
    accept = base64.b64encode(
        hashlib.sha1((key + '258EAFA5-E914-47DA-95CA-C5AB0DC85B11').encode()).digest()
    ).decode()
    connection = http.client.HTTPSConnection(address, PORT, timeout=2, context=tls_context())
    try:
        connection.request('GET', '/socket.io/?EIO=4&transport=websocket', headers={
            'Origin': origin,
            'Upgrade': 'websocket',
            'Connection': 'Upgrade',
            'Sec-WebSocket-Version': '13',
            'Sec-WebSocket-Key': key,
        })
        response = connection.getresponse()
        return response.status == 101 and response.getheader('Sec-WebSocket-Accept') == accept
    finally:
        connection.close()
