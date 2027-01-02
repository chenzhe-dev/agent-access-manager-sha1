"""Synthetic inventory and mocked transports only; no real network traffic."""
import base64
import hashlib
import json
import os
import ssl
import subprocess
import time
import unittest
from unittest.mock import Mock, patch

from test_fnos import app, handler, ADMIN
import host_network as host
from network_monitor import NetworkMonitor, public_snapshot
import agent_network as agent

A='2606:4700::1'
B='2606:4700::2'
C='2606:4700::3'


def addr(ip=A, **flags):
    return {'family':'inet6','local':ip,'prefixlen':64,'scope':'global',
            'preferred_life_time':100,'valid_life_time':200,**flags}


def sample(*addresses, state='UP', up=True):
    return host.parse_inventory(json.dumps([
        {'ifname':'eth0','operstate':state,'flags':['UP'] if up else [],
         'addr_info':list(addresses)},
        {'ifname':'lo','operstate':'UNKNOWN','flags':['UP'],'addr_info':[]}
    ]), 'eth0')


class InventoryTests(unittest.TestCase):
    def test_ipv4_ipv6_types_and_states(self):
        s=sample(addr(A),addr(B,temporary=True),addr(C,preferred_life_time=0),
                 addr('2606:4700::4',flags=['tentative']),addr('2606:4700::5',dadfailed=True),
                 addr('2606:4700::6',valid_life_time=0),addr('fd00::1'),
                 addr('fe80::1',scope='link'),addr('ff02::1'),addr('2001:db8::1'),
                 {'family':'inet','local':'192.168.1.2','prefixlen':24,'scope':'global','valid_life_time':'forever'})
        self.assertEqual(s['candidates'],[A])
        indexed={r['address']:r for r in s['addresses']}
        self.assertEqual(indexed['192.168.1.2']['type'],'private_ipv4')
        self.assertEqual(indexed['fd00::1']['type'],'unique_local')
        self.assertEqual(indexed['fe80::1']['type'],'link_local')
        self.assertTrue(indexed[B]['temporary'])
        self.assertTrue(indexed[C]['deprecated'])
        self.assertEqual(indexed['2606:4700::4']['status'],'unavailable')
        self.assertEqual(indexed['2606:4700::5']['status'],'unavailable')
        self.assertEqual(indexed['2606:4700::6']['status'],'unavailable')

    def test_multi_address_and_interface_not_ready(self):
        self.assertEqual(sample(addr(B),addr(A))['candidates'],[A,B])
        down=sample(addr(A),state='DOWN')
        self.assertEqual(down['state'],'abnormal')
        self.assertEqual(down['candidates'],[])
        self.assertEqual(down['addresses'][0]['status'],'unavailable')
        self.assertEqual(host.parse_inventory('[]','eth0')['reason'],'interface_missing')
        self.assertEqual(host.parse_inventory('[]',None)['state'],'not_configured')
        self.assertEqual(sample(addr(A),state='UNKNOWN')['candidates'],[A])

    def test_incomplete_and_malformed_queries_not_valid_empty(self):
        for row in [addr(A,valid_life_time=None),addr(A,prefixlen=129),addr('invalid'),addr(A,family='inet')]:
            with self.assertRaises(ValueError):
                sample(row)
        with self.assertRaises(ValueError):
            sample(addr(A),addr(A))

    def test_command_fixed_and_query_only(self):
        with patch.dict(os.environ,{'AAM_INTERFACE':'eth0'}),patch.object(host.subprocess,'check_output',return_value=b'[]') as cmd:
            self.assertEqual(host.inventory()['reason'],'interface_missing')
            cmd.assert_called_once_with(['/usr/bin/ip','-j','addr','show'],timeout=2,stderr=subprocess.DEVNULL)
        with patch.dict(os.environ,{'AAM_INTERFACE':'$(bad)'}),patch.object(host.subprocess,'check_output',return_value=b'[]'):
            self.assertEqual(host.inventory()['state'],'not_configured')


class MonitorTests(unittest.TestCase):
    def test_multi_change_loss_restore_and_deduplication(self):
        items=iter([sample(addr(A)),sample(addr(A),addr(B)),sample(addr(B),addr(A)),
                    sample(addr(B),addr(C)),sample(addr(C)),sample(),sample(addr(A))])
        clock=iter(range(100,107)).__next__
        m=NetworkMonitor(lambda:next(items),clock)
        self.assertIsNone(m.refresh()['lastChange'])
        added=m.refresh()['lastChange'];self.assertEqual(added,{'kind':'added','at':101,'added':1,'removed':0})
        self.assertEqual(m.refresh()['lastChange'],added)
        self.assertEqual(m.refresh()['lastChange']['kind'],'changed')
        self.assertEqual(m.refresh()['lastChange']['kind'],'removed')
        self.assertEqual(m.refresh()['lastChange']['kind'],'lost')
        self.assertEqual(m.refresh()['lastChange']['kind'],'restored')

    def test_failed_missing_down_and_temporary_observations(self):
        good=sample(addr(A),addr(B,temporary=True))
        items=iter([good,subprocess.TimeoutExpired('ip',2),sample(addr(A),state='DOWN'),
                    host.parse_inventory('[]','eth0'),sample(addr(A),addr(C,temporary=True)),sample(addr(B))])
        def collect():
            value=next(items)
            if isinstance(value,Exception):raise value
            return value
        m=NetworkMonitor(collect,iter(range(1,7)).__next__)
        first=m.refresh()
        for _ in range(3):
            failed=m.refresh();self.assertEqual(failed['lastValidAt'],first['lastValidAt'])
            self.assertIsNone(failed['lastChange'])
            self.assertIsNone(public_snapshot(failed)['candidateCount'])
        restored=m.refresh();self.assertEqual(restored['recoveredAt'],5)
        self.assertIsNone(restored['lastChange'])
        self.assertEqual(m.refresh()['lastChange']['kind'],'changed')

    def test_masked_snapshot_no_raw_or_prior_addresses(self):
        m=NetworkMonitor(lambda:sample(addr(A)),lambda:100)
        s=m.refresh()
        hidden=public_snapshot(s)
        self.assertNotIn(A,json.dumps(hidden))
        self.assertNotIn('candidates',hidden)
        self.assertEqual(public_snapshot(s,True)['addresses'][0]['address'],A)
        self.assertEqual(m.snapshot()['checkedAt'],100)


class DiagnosticTests(unittest.TestCase):
    def fixture(self,response=None,connect_error=None,tls_error=None,context_error=None,verified=True):
        raw=Mock();wrapped=Mock();ctx=Mock()
        ctx.verify_mode=ssl.CERT_REQUIRED if verified else ssl.CERT_NONE
        ctx.check_hostname=verified
        ctx.wrap_socket.return_value=wrapped
        if tls_error:ctx.wrap_socket.side_effect=tls_error
        factory=Mock(return_value=ctx,side_effect=context_error)
        wrapped.recv.return_value=response or b''
        connect=Mock(return_value=raw,side_effect=connect_error)
        with patch.object(agent.socket,'create_connection',connect),patch.object(agent.os,'urandom',return_value=b'x'*16):
            report=agent.probe(A,3443,time.monotonic()+7,factory)
        return report,raw,wrapped,ctx,connect

    def test_valid_tls_and_upgrade_and_exact_target(self):
        key=base64.b64encode(b'x'*16).decode()
        accept=base64.b64encode(hashlib.sha1((key+'258EAFA5-E914-47DA-95CA-C5AB0DC85B11').encode()).digest())
        payload=b'HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: '+accept+b'\r\n\r\n'
        report,raw,wrapped,ctx,connect=self.fixture(payload)
        self.assertTrue(all(s['status']=='normal' for s in report.values()))
        self.assertEqual(connect.call_args.args[0],(A,3443))
        ctx.wrap_socket.assert_called_once_with(raw,server_hostname=A)
        self.assertIn(b'Origin: https://[2606:4700::1]:3443',wrapped.sendall.call_args.args[0])
        self.assertNotIn(b'Cookie:',wrapped.sendall.call_args.args[0])
        wrapped.close.assert_called_once()

    def test_tcp_tls_https_and_websocket_failures_are_distinct(self):
        report,*_=self.fixture(connect_error=ConnectionRefusedError())
        self.assertEqual(report['tcp'],agent.stage('abnormal','connection_failed'))
        self.assertEqual(report['tls']['status'],'unknown')
        report,*_=self.fixture(tls_error=ssl.SSLCertVerificationError())
        self.assertEqual(report['tls']['reason'],'certificate_verification_failed')
        self.assertEqual(report['https']['status'],'unknown')
        report,*_=self.fixture(context_error=FileNotFoundError())
        self.assertEqual(report['tls']['reason'],'trust_unavailable')
        report,*_=self.fixture(verified=False)
        self.assertEqual(report['tls']['status'],'unknown')
        report,*_=self.fixture(connect_error=TimeoutError())
        self.assertEqual(report['tcp']['reason'],'timeout')
        report,*_=self.fixture(b'invalid\r\n\r\n')
        self.assertEqual(report['https']['status'],'abnormal')
        report,*_=self.fixture(b'HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n')
        self.assertEqual(report['https']['status'],'normal')
        self.assertEqual(report['websocket']['reason'],'websocket_rejected')

    def test_masked_reports_single_candidate_and_bounded_attempts(self):
        result={k:agent.stage('normal') for k in agent.STAGES}
        partial={**result,'websocket':agent.stage('abnormal','websocket_rejected')}
        probe=Mock(side_effect=[partial,result])
        report=agent.diagnose(sample(addr(A),addr(B)),check=probe)
        self.assertTrue(report['ready']);self.assertEqual(report['attempted'],2)
        self.assertNotIn(A,json.dumps(report));self.assertNotIn(B,json.dumps(report))
        self.assertEqual(report['scope'],'nas_local')
        visible=agent.diagnose(sample(addr(B)),reveal=True,check=Mock(return_value=result))
        self.assertEqual(visible['url'],f'https://[{B}]:3443/')
        probe=Mock(return_value=partial)
        failed=agent.diagnose(sample(addr(A),addr(B),addr(C),addr('2606:4700::4')),check=probe)
        self.assertEqual(probe.call_count,3);self.assertFalse(failed['ready'])
        self.assertNotIn('url',failed)

    def test_no_target_no_probe_and_invalid_port(self):
        probe=Mock()
        report=agent.diagnose(sample(),check=probe)
        self.assertEqual(report['address']['reason'],'no_candidate')
        with patch.dict(os.environ,{'AAM_PORT':'0'}):
            report=agent.diagnose(sample(addr(A)),check=probe)
            self.assertEqual(report['stages']['tcp']['status'],'not_configured')
        probe.assert_not_called()


class NetworkRoutes(unittest.TestCase):
    def test_admin_only_default_redacted_and_explicit_reveal(self):
        m=NetworkMonitor(lambda:sample(addr(A)),lambda:100)
        with patch.object(app,'NETWORK',m):
            for path in ('status','addresses','diagnostic'):
                obj=handler(app.Handler,app.NETWORK_BASE+'/'+path)
                obj.do_GET();self.assertEqual(obj.result[0],403)
            obj=handler(app.Handler,app.NETWORK_BASE+'/status',ADMIN);obj.do_GET()
            self.assertEqual(obj.result[0],200);self.assertNotIn(A.encode(),obj.result[1])
            for headers in (ADMIN,ADMIN+[('X-AAM-Network-View','1'),('Sec-Fetch-Site','cross-site')],
                            ADMIN+[('X-AAM-Network-View','1'),('X-AAM-Network-View','1')]):
                obj=handler(app.Handler,app.NETWORK_BASE+'/addresses',headers);obj.do_GET()
                self.assertEqual(obj.result[0],403)
            obj=handler(app.Handler,app.NETWORK_BASE+'/addresses',ADMIN+[('X-AAM-Network-View','1')]);obj.do_GET()
            self.assertIn(A.encode(),obj.result[1])
            obj=handler(app.Handler,app.NETWORK_BASE+'/diagnostic?host=evil',ADMIN);obj.do_GET()
            self.assertEqual(obj.result[0],404)

    def test_diagnostic_route_does_not_request_reveal(self):
        with patch.object(app,'network_diagnostic',return_value={'scope':'nas_local'}) as call:
            obj=handler(app.Handler,app.NETWORK_BASE+'/diagnostic',ADMIN);obj.do_GET()
            self.assertEqual(obj.result[0],200);call.assert_called_once_with()
        self.assertNotIn(A.encode(),app.HTML)
