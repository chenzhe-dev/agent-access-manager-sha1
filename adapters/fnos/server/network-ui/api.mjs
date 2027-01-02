const BASE='/app/codex-mobile-link/api/network/v1';
const states=['normal','abnormal','unknown','not_configured'];
const reasons=['interface_not_configured','interface_missing','interface_down','query_failed','no_candidate','port_not_configured','trust_unavailable','certificate_verification_failed','timeout','tls_failed','connection_failed','http_failed','websocket_rejected'];
const kinds=['unspecified','loopback','link_local','multicast','unique_local','global_unicast','public_ipv4','private_ipv4','other'];
const time=v=>v===null||Number.isSafeInteger(v)&&v>=0;
const count=v=>v===null||Number.isSafeInteger(v)&&v>=0&&v<=256;
const reason=v=>v===null||reasons.includes(v);
function service(value){
  if(value?.service!=='Codex Mobile'||value.scheme!=='https'||value.target!=='interface_ipv6_candidates'||
     !(value.port===null||Number.isInteger(value.port)&&value.port>0&&value.port<=65535))throw Error('invalid_service');
  return {service:value.service,scheme:value.scheme,port:value.port,target:value.target};
}
function phase(v){
  if(!states.includes(v?.status)||!reason(v.reason))throw Error('invalid_diagnostic');
  return {status:v.status,reason:v.reason};
}
export function parseDiagnostic(v){
  if(v?.scope!=='nas_local'||typeof v.ready!=='boolean'||typeof v.repairable!=='boolean'||
     !time(v.checkedAt)||v.checkedAt===null||!count(v.candidateCount)||!Number.isInteger(v.attempted)||v.attempted<0||v.attempted>3||!Number.isInteger(v.certificateFailures)||v.certificateFailures<0||v.certificateFailures>v.attempted||!Number.isInteger(v.unreadyTargets)||v.unreadyTargets<0||v.unreadyTargets>v.attempted)throw Error('invalid_diagnostic');
  const stages=Object.fromEntries(['tcp','tls','https','websocket'].map(k=>[k,phase(v.stages?.[k])]));
  if(v.ready!==Object.values(stages).every(s=>s.status==='normal')||
     (v.ready&&(v.address?.status!=='normal'||!v.candidateCount||!v.attempted||!v.service?.port||v.unreadyTargets===v.attempted)))throw Error('invalid_diagnostic');
  return {scope:v.scope,ready:v.ready,repairable:v.repairable,checkedAt:v.checkedAt,service:service(v.service),address:phase(v.address),stages,attempted:v.attempted,certificateFailures:v.certificateFailures,unreadyTargets:v.unreadyTargets,candidateCount:v.candidateCount};
}
export function parseInventory(v,reveal=false){
  if(!states.includes(v?.state)||!reason(v.reason)||!time(v.checkedAt)||v.checkedAt===null||!time(v.lastValidAt)||!time(v.recoveredAt)||
     !count(v.candidateCount)||v.revealed!==reveal||!Array.isArray(v.interfaces)||v.interfaces.length>256||!Array.isArray(v.addresses)||v.addresses.length>256||
     !(v.interface===null||typeof v.interface==='string'&&v.interface.length<=15))throw Error('invalid_inventory');
  const interfaces=v.interfaces.map(i=>{
    if(typeof i.name!=='string'||i.name.length>15||!['UP','DOWN','UNKNOWN','DORMANT','LOWERLAYERDOWN','NOTPRESENT','TESTING'].includes(i.state)||typeof i.administrativeUp!=='boolean')throw Error('invalid_interface');
    return {name:i.name,state:i.state,administrativeUp:i.administrativeUp};
  });
  const addresses=v.addresses.map(a=>{
    if(![4,6].includes(a.family)||!Number.isInteger(a.prefixLength)||a.prefixLength<0||a.prefixLength>(a.family===4?32:128)||
       !kinds.includes(a.type)||!['available','unavailable','deprecated','unknown'].includes(a.status)||['temporary','deprecated','candidate'].some(k=>typeof a[k]!=='boolean'))throw Error('invalid_address');
    if(reveal&&!(typeof a.address==='string'&&a.address.length<=45&&/^[0-9a-f:.]+$/i.test(a.address)))throw Error('invalid_address');
    return {family:a.family,prefixLength:a.prefixLength,type:a.type,status:a.status,temporary:a.temporary,deprecated:a.deprecated,candidate:a.candidate,...(reveal?{address:a.address}:{})};
  });
  let change=null;
  if(v.lastChange!==null){
    const c=v.lastChange;
    if(!['added','removed','changed','lost','restored'].includes(c?.kind)||!time(c.at)||c.at===null||!count(c.added)||c.added===null||!count(c.removed)||c.removed===null)throw Error('invalid_change');
    change={kind:c.kind,at:c.at,added:c.added,removed:c.removed};
  }
  return {interface:v.interface,interfaces,addresses,state:v.state,reason:v.reason,checkedAt:v.checkedAt,lastValidAt:v.lastValidAt,
    recoveredAt:v.recoveredAt,lastChange:change,candidateCount:v.candidateCount,revealed:reveal,service:service(v.service)};
}
export function createNetworkApi(fetcher=fetch,timeout=10000){
  async function get(path,reveal=false){
    const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),timeout);
    try{
      const res=await fetcher(BASE+path,{credentials:'same-origin',cache:'no-store',redirect:'error',signal:controller.signal,
        ...(reveal?{headers:{'X-AAM-Network-View':'1'}}:{})});
      if(res.status!==200||!res.headers.get('content-type')?.startsWith('application/json'))throw Error('network_unavailable');
      return await res.json();
    }finally{clearTimeout(timer);}
  }
  return {status:async()=>parseInventory(await get('/status')),
    reveal:async()=>parseInventory(await get('/addresses',true),true),
    diagnostic:async()=>parseDiagnostic(await get('/diagnostic'))};
}
