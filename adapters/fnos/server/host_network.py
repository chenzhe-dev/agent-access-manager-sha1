"""Read-only Linux/fnOS interface inventory. No external reachability inference."""
import ipaddress
import json
import os
import re
import subprocess

IFACE = re.compile(r'[A-Za-z0-9_.:-]{1,15}\Z')
GLOBAL_UNICAST = ipaddress.IPv6Network('2000::/3')
MAX_OUTPUT = 1024 * 1024


def configured_interface():
    value = os.environ.get('AAM_INTERFACE', 'eno1-ovs')
    return value if IFACE.fullmatch(value) else None


def address_kind(address):
    if address.is_unspecified:
        return 'unspecified'
    if address.is_loopback:
        return 'loopback'
    if address.is_link_local:
        return 'link_local'
    if address.is_multicast:
        return 'multicast'
    if address.version == 6:
        if address in ipaddress.IPv6Network('fc00::/7'):
            return 'unique_local'
        if address in GLOBAL_UNICAST and address.is_global:
            return 'global_unicast'
    elif address.is_global:
        return 'public_ipv4'
    elif any(address in n for n in map(ipaddress.IPv4Network, ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16'))):
        return 'private_ipv4'
    return 'other'


def lifetime(value):
    if value == 'forever':
        return True
    if type(value) is int and value >= 0:
        return value > 0
    return None


def flags(row):
    value = row.get('flags', [])
    if not isinstance(value, list) or any(not isinstance(v, str) for v in value):
        raise ValueError('invalid flags')
    return {v.lower() for v in value}


def parse_inventory(raw, selected):
    """Normalize real ip -j addr records; only selected interface addresses."""
    rows = json.loads(raw)
    if not isinstance(rows, list) or len(rows) > 256:
        raise ValueError('invalid inventory')
    interfaces, addresses, candidates = [], [], set()
    names = set()
    current = None
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError('invalid interface record')
        name = row['ifname']
        if not isinstance(name, str) or not IFACE.fullmatch(name) or name in names:
            raise ValueError('invalid interface')
        names.add(name)
        state = str(row.get('operstate', 'UNKNOWN')).upper()
        up = 'up' in flags(row)
        usable = up and state in ('UP', 'UNKNOWN')
        item = {'name': name, 'state': state if state in ('UP','DOWN','UNKNOWN','DORMANT','LOWERLAYERDOWN','NOTPRESENT','TESTING') else 'UNKNOWN',
                'administrativeUp': up}
        interfaces.append(item)
        if name != selected:
            continue
        current = usable
        entries = row.get('addr_info')
        if not isinstance(entries, list) or len(entries) > 256:
            raise ValueError('invalid addresses')
        seen = set()
        for entry in entries:
            if not isinstance(entry, dict):
                raise ValueError('invalid address record')
            if entry.get('family') not in ('inet', 'inet6'):
                continue
            address = ipaddress.ip_address(entry['local'])
            if address.version != (4 if entry['family'] == 'inet' else 6):
                raise ValueError('invalid family')
            prefix = entry['prefixlen']
            if type(prefix) is not int or not 0 <= prefix <= address.max_prefixlen or address.compressed in seen:
                raise ValueError('invalid address')
            seen.add(address.compressed)
            ff = flags(entry)
            # iproute2 may expose flags as booleans or as a flags array.
            def has(flag):
                return flag in ff or entry.get(flag) is True
            temporary = has('temporary') or (address.version == 6 and has('secondary'))
            preferred = lifetime(entry.get('preferred_life_time'))
            valid = lifetime(entry.get('valid_life_time'))
            deprecated = has('deprecated') or preferred is False
            unavailable = not usable or has('tentative') or has('dadfailed') or valid is False
            # Missing lifetime means unknown, not an authoritative deletion of a candidate.
            kind = address_kind(address)
            if (address.version == 6 and kind == 'global_unicast' and entry.get('scope') == 'global'
                    and usable and not temporary and not deprecated and not unavailable
                    and (preferred is None or valid is None)):
                raise ValueError('unknown global address lifetime')
            status = 'unavailable' if unavailable else 'deprecated' if deprecated else 'unknown' if valid is None else 'available'
            candidate = (address.version == 6 and kind == 'global_unicast' and entry.get('scope') == 'global'
                         and status == 'available' and preferred is True and not temporary)
            addresses.append({'address': address.compressed, 'family': address.version, 'prefixLength': prefix,
                              'type': kind, 'status': status, 'temporary': temporary, 'deprecated': deprecated,
                              'candidate': candidate})
            if candidate:
                candidates.add(address.compressed)
    return {'interface': selected, 'interfaces': sorted(interfaces,key=lambda x:x['name']),
            'state': 'not_configured' if selected is None else 'unknown' if current is None else 'normal' if current else 'abnormal',
            'reason': 'interface_not_configured' if selected is None else 'interface_missing' if current is None else None if current else 'interface_down',
            'addresses': sorted(addresses, key=lambda x:(x['family'], int(ipaddress.ip_address(x['address'])))),
            'candidates': sorted(candidates, key=lambda x:int(ipaddress.ip_address(x)))}


def inventory():
    # Fixed command and no shell; no caller-supplied target or network traffic.
    selected = configured_interface()
    data = subprocess.check_output(['/usr/bin/ip', '-j', 'addr', 'show'], timeout=2, stderr=subprocess.DEVNULL)
    if len(data) > MAX_OUTPUT:
        raise ValueError('inventory too large')
    return parse_inventory(data, selected)
