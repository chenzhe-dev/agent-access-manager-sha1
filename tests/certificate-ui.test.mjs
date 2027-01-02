import test from 'node:test';
import assert from 'node:assert/strict';
import {createCertificateApi} from '../adapters/fnos/server/certificate-ui/api.mjs';
import {currentAddressMatch} from '../adapters/fnos/server/certificate-ui/view.mjs';
import {createAlertModel,deriveAlerts} from '../adapters/fnos/server/certificate-ui/alerts.mjs';

const network={state:'normal',candidateCount:1,lastChange:null,recoveredAt:null};
const diagnostic={checkedAt:10,stages:{tcp:{status:'normal'},tls:{status:'normal'},https:{status:'normal'},websocket:{status:'normal'}},certificateFailures:0};
const certificate={checkedAt:10,networkCheckedAt:10,services:[{service:'agent',codes:[]},{service:'fnos',codes:[]}]};
test('healthy observations, disabled by default is not an error',()=>{
  assert.deepEqual(deriveAlerts({network,diagnostic,certificate,authorization:'disabled'}),[]);
});
test('combined real errors with independent levels and navigation',()=>{
  const rows=deriveAlerts({network,diagnostic:{...diagnostic,stages:{...diagnostic.stages,websocket:{status:'abnormal'}}},
    certificate:{...certificate,services:[{service:'agent',codes:['expires_7','san_mismatch','chain_failed']},{service:'fnos',codes:['expires_30']}]},
    authorization:'needs_reauthorization'});
  assert.equal(rows.length,6);assert.equal(rows.find(x=>x.id==='fnos_expires_30').level,'warning');
  assert.equal(rows.find(x=>x.id==='authorization').page,'devices');
  assert.equal(rows.find(x=>x.id==='connection_websocket').page,'network');
  assert.equal(rows.find(x=>x.id==='agent_san_mismatch').page,'certificates');
});
test('IP change stales prior results, fresh observations clear change',()=>{
  const changed={...network,lastChange:{at:20}};
  const rows=deriveAlerts({network:changed,diagnostic,certificate});
  assert.ok(rows.some(x=>x.id==='ipv6_change'));
  assert.ok(rows.some(x=>x.id==='agent_certificate_stale'));
  assert.deepEqual(deriveAlerts({network:changed,diagnostic:{...diagnostic,checkedAt:21},certificate:{...certificate,networkCheckedAt:21}}),[]);
});
test('uncertain observations and network down not mistaken as success',()=>{
  const rows=deriveAlerts({network:null,diagnostic:null,certificate:null,deviceUnavailable:true});
  assert.deepEqual(rows.map(x=>x.id),['network_unknown','diagnostic_unknown','certificate_unknown','device_unknown']);
  assert.equal(deriveAlerts({network:{state:'normal',candidateCount:0}})[0].id,'network_unavailable');
});
test('deduplication and recovery without duplicate history',()=>{
  const calls=[];
  const update=createAlertModel(rows=>calls.push(rows));
  const failure={...certificate,services:[{service:'agent',codes:['chain_failed','chain_failed']}]};
  update({network,diagnostic,certificate:failure});update({certificate:failure});assert.equal(calls.length,1);assert.equal(calls[0].length,1);
  update({certificate});assert.equal(calls.length,2);assert.deepEqual(calls[1],[]);
});
test('same origin, action header, no-store and fixed endpoints',async()=>{
  const requests=[];
  const api=createCertificateApi(async(url,options)=>{
    requests.push({url,options});
    if(url.endsWith('/check'))return {status:202};
    return {status:200,headers:{get:()=> 'application/json'},json:async()=>({checking:false,report:null})};
  });
  await api.status();await api.details();await api.check();
  await api.inspect(new Blob(['public cert']));
  assert.ok(requests.every(r=>r.options.credentials==='same-origin'&&r.options.cache==='no-store'&&r.options.redirect==='error'&&r.options.headers['X-AAM-Certificate-Action']==='1'));
  assert.equal(requests[3].options.headers['Content-Type'],'application/octet-stream');
  assert.throws(()=>api.inspect(new Blob([new Uint8Array(65537)])));
  assert.throws(()=>api.download('../../secret'));
  assert.equal(requests.length,4);
});
test('download types, admin denial and invalid content',async()=>{
  const api=createCertificateApi(async()=>({status:200,headers:{get:()=> 'application/pkix-cert'},blob:async()=>new Blob(['DER'])}));
  assert.equal((await api.download('cer')).size,3);
  await assert.rejects(createCertificateApi(async()=>({status:403})).download('pem'));
  await assert.rejects(createCertificateApi(async()=>({status:200,headers:{get:()=> 'text/html'}})).download('cer'));
});

test('compare browser HTTPS address with observed SAN without choosing a probe target',()=>{
  const cert={san:{ipv4:['192.0.2.1'],ipv6:['2001:db8::1'],dns:['example.invalid','*.example.invalid']}};
  for(const url of ['https://192.0.2.1/','https://[2001:0db8::1]:443/','https://sub.example.invalid/'])assert.equal(currentAddressMatch(cert,new URL(url)),true);
  for(const url of ['https://192.0.2.2/','https://a.b.example.invalid/'])assert.equal(currentAddressMatch(cert,new URL(url)),false);
  assert.equal(currentAddressMatch(cert,new URL('http://example.invalid/')),null);
});
