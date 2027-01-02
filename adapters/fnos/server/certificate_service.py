"""Read-only inspection of certificates actually presented by configured TLS targets."""
import ipaddress
import os
from pathlib import Path
import ssl
import subprocess
import threading
import time
from certificate_info import PEM, canonical, inspect, openssl, san_matches, verify_chain, MAX_CERT
from production_gate import precise_origin, trusted_bytes, PROFILE
from public_ca import reviewed_root

INTERVAL=300
ERRORS=(OSError,ValueError,TypeError,ssl.SSLError,subprocess.SubprocessError,AttributeError,UnicodeError,KeyError,IndexError,OverflowError,RecursionError)


def targets(sample, port):
    # Only deployment config can select fnOS target; no request headers, URL
    # parameters, client Origin, or user-uploaded SAN ever become probe targets.
    fnos=None
    if PROFILE=='production':
        try:
            origin=precise_origin(os.environ.get('AAM_FNOS_HTTPS_ORIGIN',''))
            fnos=(origin.hostname,origin.port or 443)
        except ValueError:
            pass
    agent=[]
    if port and sample['state']=='normal':
        for address in sample['candidates'][:3]:
            ip=ipaddress.IPv6Address(address)
            if ip.is_global and ip in ipaddress.IPv6Network('2000::/3'):
                agent.append((ip.compressed,port))
    return fnos,agent


def presented(host,port):
    try:
        ip=ipaddress.ip_address(host)
    except ValueError:
        ip=None
    connect=f'[{host}]:{port}' if ip and ip.version==6 else f'{host}:{port}'
    identity=['-noservername','-verify_ip',host] if ip else ['-servername',host,'-verify_hostname',host]
    # Inspection-only TLS handshake: OpenSSL performs verification and reports
    # the peer chain even on certificate errors. No application data is sent;
    # no connection is used for authenticated traffic. The observed chain is
    # independently validated below, never treated as trusted from this output.
    result=openssl(['s_client','-connect',connect,'-showcerts','-verify','8','-no_ign_eof',*identity],timeout=4)
    # Limit the number and size of certificates; the first is the peer leaf.
    matches=list(PEM.finditer(result.stdout))
    if not matches or len(matches)>10:
        raise ValueError('no peer certificate')
    return [canonical(m[0]) for m in matches]


def inspect_target(host,port,trust,trust_scope,probe=presented,now=lambda:int(time.time()*1000)):
    item={'target':host,'port':port,'checkedAt':now(),'source':'service_presented',
          'state':'unknown','certificate':None,'sanMatch':None,'chain':'unknown','trustScope':trust_scope,
          'clientTrust':'unknown','reason':None}
    try:
        certs=probe(host,port)
        leaf,info=inspect(certs[0])
        item.update(state='observed',certificate=info,sanMatch=san_matches(info,host))
        if trust_scope=='agent_configured_ca' and trust is None:
            item['reason']='trust_not_configured'
        else:
            try:
                item['chain']=verify_chain(leaf,certs[1:],trust)
            except ERRORS:
                item['reason']='chain_unavailable'
    except ERRORS:
        item['reason']='certificate_unavailable'
    item['checkedAt']=now()
    return item


def collect(sample,port):
    fnos,agent=targets(sample,port)
    trust=None
    try:
        ca_path=os.environ.get('AAM_CA_FILE')
        if ca_path:
            trust=canonical(trusted_bytes(Path(ca_path),MAX_CERT))
        # No fallback to global trust for the Agent configured-CA diagnosis.
    except ERRORS:
        pass
    _,root=reviewed_root()
    results=[]
    for service, endpoints, anchor, scope in (
        ('fnos',[fnos] if fnos else [],None,'nas_system'),
        ('agent',agent,trust,'agent_configured_ca')):
        if not endpoints:
            results.append({'service':service,'state':'not_configured' if service=='fnos' or not port else 'unknown',
                            'reason':'target_unavailable','targets':[]})
        else:
            results.append({'service':service,'state':'checked','reason':None,
                            'targets':[inspect_target(h,p,anchor,scope) for h,p in endpoints]})
    return {'checkedAt':int(time.time()*1000),'networkCheckedAt':sample['checkedAt'],
            'services':results,'publicRoot':root}


class CertificateMonitor:
    def __init__(self,network,port,check=collect):
        self.network,self.port,self.check=network,port,check
        self.lock=threading.Lock()
        self.wake=threading.Event()
        self.stop_event=threading.Event()
        self.report=None
        self.checking=False
        self.last_request=None

    def request(self):
        # Coalesce repeated actions; never start another worker.
        with self.lock:
            now=time.monotonic()
            if not self.checking and (self.last_request is None or now-self.last_request>=10):
                self.last_request=now
                self.wake.set()

    def snapshot(self):
        with self.lock:
            return self.report,self.checking or self.wake.is_set()

    def run_once(self):
        with self.lock:
            self.checking=True
        report=None
        try:
            report=self.check(self.network(),self.port())
        except ERRORS:
            report=None
        finally:
            with self.lock:
                self.report=report
                self.checking=False

    def start(self):
        def worker():
            while not self.stop_event.is_set():
                self.wake.clear()
                self.run_once()
                self.wake.wait(INTERVAL)
        threading.Thread(target=worker,name='certificate-monitor',daemon=True).start()

    def stop(self):
        self.stop_event.set()
        self.wake.set()


def summary(report):
    """Overview receives fixed classifications, never subject, SAN or target."""
    if report is None:
        return None
    result=[]
    for service in report['services']:
        codes=set()
        if service['state']!='checked':
            codes.add('certificate_unknown' if service['state']=='unknown' else 'not_configured')
        for target in service['targets']:
            cert=target['certificate']
            if cert is None:
                codes.add('certificate_unknown')
                continue
            validity=cert['validity']
            if validity!='valid':
                codes.add(validity)
            elif cert['daysRemaining']<=7:
                codes.add('expires_7')
            elif cert['daysRemaining']<=30:
                codes.add('expires_30')
            if target['sanMatch'] is False:
                codes.add('san_mismatch')
            if target['chain']=='failed':
                codes.add('chain_failed')
            elif target['chain']=='unknown':
                codes.add('chain_unknown')
        result.append({'service':service['service'],'codes':sorted(codes)})
    return {'checkedAt':report['checkedAt'],'networkCheckedAt':report['networkCheckedAt'],'services':result,'publicRoot':report['publicRoot']['state'] if 'publicRoot' in report else 'unknown'}
