"""Temporary public X.509 fixtures only; no production services or keys."""
import io
import os
from pathlib import Path
import ssl
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch,Mock
import json
import socket
import threading

from test_fnos import app,handler,ADMIN
import certificate_info as ci
import certificate_service as cs
import public_ca

HEAD=ADMIN+[('X-AAM-Certificate-Action','1'),('Sec-Fetch-Site','same-origin')]


class Certificates(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.path=Path(cls.tmp.name)
        def cmd(*args):
            subprocess.run(['/usr/bin/openssl',*args],cwd=cls.path,check=True,
                           stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        cls.cmd=staticmethod(cmd)
        for name in ('root','other'):
            cmd('req','-x509','-newkey','rsa:2048','-nodes','-days','365','-subj','/CN=Test '+name,
                '-addext','basicConstraints=critical,CA:TRUE','-addext','keyUsage=critical,keyCertSign,cRLSign',
                '-keyout',name+'.key','-out',name+'.pem')
        cmd('req','-newkey','rsa:2048','-nodes','-subj','/CN=not-san.invalid','-keyout','leaf.key','-out','leaf.csr')
        (cls.path/'index').write_text('')
        (cls.path/'serial').write_text('1000\n')
        (cls.path/'ca.conf').write_text('''[ca]
default_ca=issuer
[issuer]
database=index
serial=serial
new_certs_dir=.
certificate=root.pem
private_key=root.key
default_md=sha256
default_days=90
policy=policy
unique_subject=no
x509_extensions=leaf
[policy]
commonName=supplied
[leaf]
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature,keyEncipherment
extendedKeyUsage=serverAuth
subjectAltName=IP:192.0.2.1,IP:2001:db8::1,DNS:example.invalid,DNS:*.example.invalid
''')
        for name,dates in (('leaf',[]),('expired',['-startdate','200101000000Z','-enddate','210101000000Z']),
                           ('future',['-startdate','490101000000Z','-enddate','491201000000Z'])):
            cmd('ca','-batch','-notext','-config','ca.conf','-in','leaf.csr','-out',name+'.pem',*dates)
        cls.root,cls.root_info=ci.inspect((cls.path/'root.pem').read_bytes())
        cls.other=ci.canonical((cls.path/'other.pem').read_bytes())
        cls.leaf,cls.leaf_info=ci.inspect((cls.path/'leaf.pem').read_bytes())

    def test_der_pem_canonical_metadata(self):
        self.assertEqual(ci.canonical(ci.pem(self.leaf)),self.leaf)
        i=self.leaf_info
        self.assertEqual(i['type'],'leaf')
        self.assertEqual(i['validity'],'valid')
        self.assertEqual(len(i['sha256']),64)
        self.assertTrue(i['serverAuth'])
        self.assertEqual(self.root_info['type'],'root_ca')
        self.assertFalse(self.root_info['serverAuth'])

    def test_expired_and_future_actual_certificates(self):
        self.assertEqual(ci.inspect((self.path/'expired.pem').read_bytes())[1]['validity'],'expired')
        self.assertEqual(ci.inspect((self.path/'future.pem').read_bytes())[1]['validity'],'not_yet_valid')
        self.assertEqual(ci.verify_chain(ci.canonical((self.path/'expired.pem').read_bytes()),[],self.root),'failed')

    def test_SAN_exact_IP_DNS_and_wildcard_no_CN_fallback(self):
        for host in ('192.0.2.1','2001:0db8:0:0:0:0:0:1','example.invalid','www.example.invalid'):
            self.assertTrue(ci.san_matches(self.leaf_info,host),host)
        for host in ('192.0.2.2','2001:db8::2','not-san.invalid','a.b.example.invalid','evil-example.invalid'):
            self.assertFalse(ci.san_matches(self.leaf_info,host),host)
        self.assertIsNone(ci.san_matches(self.leaf_info,None))

    def test_chain_explicit_trust_and_wrong_CA(self):
        self.assertEqual(ci.verify_chain(self.leaf,[],self.root),'verified')
        self.assertEqual(ci.verify_chain(self.leaf,[self.root],self.other),'failed')
        self.assertEqual(ci.verify_chain(self.leaf,[self.root]),'failed')

    def test_private_key_bundle_and_trailing_bytes_rejected(self):
        for raw in (b'bad',b'',(self.path/'leaf.key').read_bytes(),ci.pem(self.leaf)+ci.pem(self.root),
                    self.leaf+b'\x00',ci.pem(self.leaf)+b'-----BEGIN PRIVATE KEY-----',b'a'*(ci.MAX_CERT+1)):
            with self.assertRaises(ValueError):ci.canonical(raw)

    def test_actual_presented_metadata_and_chain_independent_of_SAN(self):
        result=cs.inspect_target('192.0.2.2',443,self.root,'agent_configured_ca',probe=lambda *_:[self.leaf,self.root])
        self.assertEqual(result['chain'],'verified')
        self.assertFalse(result['sanMatch'])
        self.assertEqual(result['clientTrust'],'unknown')
        self.assertEqual(result['source'],'service_presented')
        self.assertEqual(result['certificate']['sha256'],self.leaf_info['sha256'])

    def test_unavailable_service_or_trust_not_fake_success(self):
        def fail(*_):raise TimeoutError
        result=cs.inspect_target('192.0.2.1',443,None,'agent_configured_ca',probe=fail)
        self.assertEqual(result['state'],'unknown')
        self.assertIsNone(result['certificate'])
        result=cs.inspect_target('192.0.2.1',443,None,'agent_configured_ca',probe=lambda *_:[self.leaf])
        self.assertEqual(result['chain'],'unknown')
        self.assertEqual(result['reason'],'trust_not_configured')

    def test_IP_without_SNI_DNS_with_SNI_fixed_arguments(self):
        for host,flag in [('192.0.2.1','-noservername'),('2001:db8::1','-noservername'),('example.invalid','-servername')]:
            with patch.object(cs,'openssl',return_value=Mock(stdout=ci.pem(self.leaf))) as run:
                self.assertEqual(cs.presented(host,443),[self.leaf])
                args=run.call_args.args[0]
                self.assertIn(flag,args)
                self.assertIn('-verify',args)
                self.assertIn('-verify_ip' if flag=='-noservername' else '-verify_hostname',args)
                self.assertNotIn('-servername' if flag=='-noservername' else '-noservername',args)

    def test_real_loopback_peer_cert_without_SNI(self):
        # TLS test uses only an ephemeral local listener and generated keys.
        ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(self.path/'leaf.pem',self.path/'leaf.key')
        names=[]
        ctx.set_servername_callback(lambda sock,name,context:names.append(name))
        with socket.socket() as listener:
            try:listener.bind(('127.0.0.1',0))
            except OSError as exc:self.skipTest('loopback unavailable: '+str(exc.errno))
            listener.listen(1);listener.settimeout(5)
            def serve():
                try:
                    conn,_=listener.accept()
                    with conn:
                        conn.settimeout(4)
                        with ctx.wrap_socket(conn,server_side=True) as tls:
                            tls.recv(1)
                except OSError:pass
            thread=threading.Thread(target=serve,daemon=True);thread.start()
            certs=cs.presented('127.0.0.1',listener.getsockname()[1])
            thread.join(5)
        self.assertEqual(certs[0],self.leaf)
        self.assertEqual(names,[None])

    def test_reviewed_CA_pin_and_wrong_type_fail_closed(self):
        with patch.dict(os.environ,{'AAM_PUBLIC_CA_SHA256':self.root_info['sha256']}):
            with patch.object(public_ca,'trusted_bytes',return_value=ci.pem(self.root)) as read:
                der,status=public_ca.reviewed_root()
                self.assertEqual(der,self.root);self.assertEqual(status['state'],'available')
                read.assert_called_once_with(public_ca.ROOT_FILE,ci.MAX_CERT)
            for raw in (ci.pem(self.leaf),ci.pem(self.other),(self.path/'root.key').read_bytes()):
                with patch.object(public_ca,'trusted_bytes',return_value=raw):
                    self.assertEqual(public_ca.reviewed_root()[1]['state'],'unavailable')
            with patch.object(public_ca,'trusted_bytes',side_effect=OSError):
                self.assertIsNone(public_ca.reviewed_root()[0])
        with patch.dict(os.environ,{},clear=True),patch.object(public_ca,'trusted_bytes') as read:
            self.assertEqual(public_ca.reviewed_root()[1]['state'],'not_configured')
            read.assert_not_called()

    def test_targets_only_deployment_config_and_local_candidates(self):
        sample={'state':'normal','candidates':['2606:4700::1','2606:4700::2','2606:4700::3','2606:4700::4']}
        with patch.dict(os.environ,{'AAM_FNOS_HTTPS_ORIGIN':'https://[2001:db8::1]:8443'},clear=True):
            fnos,agents=cs.targets(sample,3443)
            self.assertEqual(fnos,('2001:db8::1',8443));self.assertEqual(len(agents),3)
        with patch.dict(os.environ,{'AAM_FNOS_HTTPS_ORIGIN':'https://host.invalid/x'},clear=True):
            self.assertIsNone(cs.targets(sample,3443)[0])
        with patch.object(cs,'PROFILE','isolated-test'),patch.dict(os.environ,{'AAM_FNOS_HTTPS_ORIGIN':'https://host.invalid'},clear=True):
            self.assertIsNone(cs.targets(sample,43443)[0])

    def test_summary_no_IP_subject_or_fingerprint_and_thresholds(self):
        t=cs.inspect_target('192.0.2.2',443,self.root,'agent_configured_ca',probe=lambda *_:[self.leaf])
        t['certificate']['daysRemaining']=7
        report={'checkedAt':1,'networkCheckedAt':1,'services':[{'service':'agent','state':'checked','targets':[t]}]}
        summary=cs.summary(report)
        self.assertEqual(summary['services'][0]['codes'],['expires_7','san_mismatch'])
        self.assertNotIn('192.0.2.2',json.dumps(summary))
        self.assertNotIn(self.leaf_info['sha256'],json.dumps(summary))
        t['certificate']['daysRemaining']=30
        self.assertIn('expires_30',cs.summary(report)['services'][0]['codes'])
        self.assertNotIn('expires_7',cs.summary(report)['services'][0]['codes'])

    def test_admin_only_routes_and_same_origin_action(self):
        for suffix in ('/status','/details','/root.cer','/root.pem'):
            path=app.CERTIFICATE_BASE+suffix
            for headers in ([],[('X-Trim-Userid','1000'),('X-Trim-Isadmin','false')]):
                obj=handler(app.Handler,path,headers);obj.do_GET();self.assertEqual(obj.result[0],403)
            if suffix!='/status':
                obj=handler(app.Handler,path,ADMIN);obj.do_GET();self.assertEqual(obj.result[0],403)
                obj=handler(app.Handler,path,ADMIN+[('X-AAM-Certificate-Action','1'),('Sec-Fetch-Site','cross-site')]);obj.do_GET()
                self.assertEqual(obj.result[0],403)
        with patch.object(app,'reviewed_root',return_value=(self.root,{})):
            for fmt,expected in [('cer',self.root),('pem',ci.pem(self.root))]:
                obj=handler(app.Handler,app.CERTIFICATE_BASE+'/root.'+fmt,HEAD);obj.do_GET()
                self.assertEqual(obj.result[:2],(200,expected))
        with patch.object(app,'reviewed_root',return_value=(None,{})):
            obj=handler(app.Handler,app.CERTIFICATE_BASE+'/root.pem',HEAD);obj.do_GET();self.assertEqual(obj.result[0],404)
        obj=handler(app.Handler,app.CERTIFICATE_BASE+'/../../server.py',HEAD);obj.do_GET();self.assertEqual(obj.result[0],404)

    def test_import_read_only_and_input_boundaries(self):
        def post(raw,headers=HEAD,extra=()):
            o=handler(app.Handler,app.CERTIFICATE_BASE+'/inspect',headers+[('Content-Type','application/octet-stream'),('Content-Length',str(len(raw))),*extra])
            o.connection=Mock();o.rfile=io.BytesIO(raw);o.do_POST();return o.result
        with patch.object(app.CERTIFICATES,'snapshot',return_value=(None,False)):
            status,body,_=post(self.leaf)
            self.assertEqual(status,200);self.assertFalse(json.loads(body)['trustChanged'])
        self.assertEqual(post(self.leaf,ADMIN)[0],403)
        self.assertEqual(post(b'x'*(ci.MAX_CERT+1))[0],413)
        self.assertEqual(post(self.leaf,extra=[('Transfer-Encoding','chunked')])[0],415)
        self.assertEqual(post(self.leaf,extra=[('Content-Length','2')])[0],400)
        self.assertEqual(post((self.path/'leaf.key').read_bytes())[0],400)
        with patch.object(app.CERTIFICATES,'request') as request:
            obj=handler(app.Handler,app.CERTIFICATE_BASE+'/check',ADMIN);obj.do_POST();self.assertEqual(obj.result[0],403)
            obj=handler(app.Handler,app.CERTIFICATE_BASE+'/check',HEAD);obj.do_POST();self.assertEqual(obj.result[0],202);request.assert_called_once()

    def test_monitor_failure_clears_old_report(self):
        check=Mock(return_value={'checkedAt':1})
        m=cs.CertificateMonitor(lambda:{},lambda:443,check)
        m.run_once();self.assertEqual(m.snapshot(),({'checkedAt':1},False))
        check.side_effect=OSError
        m.run_once();self.assertEqual(m.snapshot(),(None,False))


if __name__=='__main__':unittest.main()
