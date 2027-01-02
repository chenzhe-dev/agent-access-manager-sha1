import {createNetworkApi} from './api.mjs';
import {createNetworkModel} from './model.mjs';
const statuses={normal:'正常',abnormal:'异常',unknown:'无法确认',not_configured:'未配置',checking:'正在检查'};
const reasons={interface_not_configured:'未配置有效网络接口',interface_missing:'指定接口暂不可见',interface_down:'接口未就绪；未判定地址删除',query_failed:'地址查询失败；保留上次有效监测基线',no_candidate:'没有有效的稳定公网 IPv6 候选',port_not_configured:'服务端口配置无效',trust_unavailable:'无法加载可信 CA，请检查证书配置',certificate_verification_failed:'证书校验失败，请在证书管理中检查信任链及地址匹配',timeout:'检查超时',tls_failed:'TLS 握手失败',connection_failed:'目标 TCP 连接失败，请检查服务监听、防火墙与网络配置',http_failed:'未获得有效 HTTPS 响应',websocket_rejected:'WebSocket 升级未通过，请检查代理及服务 Origin 配置'};
const types={unspecified:'未指定',loopback:'回环',link_local:'链路本地',multicast:'组播',unique_local:'唯一本地 IPv6',global_unicast:'全局单播 IPv6',public_ipv4:'公网 IPv4',private_ipv4:'私有 IPv4',other:'其他/保留地址'};
const addressStatus={available:'可用',unavailable:'不可用',deprecated:'弃用',unknown:'无法确认'};
const changes={added:'候选地址新增',removed:'部分候选地址失效',changed:'候选地址发生变化',lost:'候选地址全部失效',restored:'候选地址恢复'};
const ifaceState={UP:'运行',DOWN:'停止',UNKNOWN:'状态未知',DORMANT:'休眠',LOWERLAYERDOWN:'下层链路断开',NOTPRESENT:'不存在',TESTING:'测试中'};
const stamp=v=>Number.isSafeInteger(v)?new Date(v).toLocaleString():'—';
function line(doc,label,value){const row=doc.createElement('div'),dt=doc.createElement('dt'),dd=doc.createElement('dd');dt.textContent=label;dd.textContent=value;row.append(dt,dd);return row;}
function description(s){return statuses[s.status]+(s.reason?' · '+(reasons[s.reason]||'无法确认'):'');}
export function createNetworkView(doc,api=createNetworkApi()){
  const el=id=>doc.getElementById(id);
  let active=false,latest=null,diagnostic=null,checking=false,diagError=false,inventoryError=false;
  function renderDiagnostic(){
    const root=el('network-stages');
    const p=el('network-diagnostic-time'), health=el('network-health');
    const stale=diagnostic&&(inventoryError||latest&&(latest.state!=='normal'||latest.lastChange?.at>diagnostic.checkedAt||latest.recoveredAt>diagnostic.checkedAt));
    root.replaceChildren();
    if(checking||!diagnostic||diagError||stale){
      for(const label of ['网络地址','Agent TCP','TLS 校验','HTTPS 响应','WebSocket 升级'])root.append(line(doc,label,checking?statuses.checking:statuses.unknown));
      health.textContent=checking?'正在检查连接…':'连接状态无法确认';
      p.textContent=checking?'正在检查…':stale?'网络状态已变化，请重新检查连接。':diagError?'诊断请求失败或超时，请重新检查。':'尚无诊断结果。';
      return;
    }
    health.textContent=diagnostic.ready?'HTTPS / WebSocket 已就绪（NAS 本机）':'连接未就绪或无法确认';
    for(const [label,stage] of [['网络地址',diagnostic.address],['Agent TCP',diagnostic.stages.tcp],['TLS 校验',diagnostic.stages.tls],['HTTPS 响应',diagnostic.stages.https],['WebSocket 升级',diagnostic.stages.websocket]])root.append(line(doc,label,description(stage)));
    p.textContent='检查时间：'+stamp(diagnostic.checkedAt)+' · 已尝试 '+diagnostic.attempted+' 个候选（最多 3 个）'+(diagnostic.unreadyTargets?' · '+diagnostic.unreadyTargets+' 个候选未就绪':'')+(diagnostic.certificateFailures?' · '+diagnostic.certificateFailures+' 个候选证书校验失败，请前往证书管理检查':'');
  }
  function render({snapshot,busy,error,details}){
    latest=snapshot;inventoryError=error;
    el('network-reveal').disabled=busy;
    el('network-refresh').disabled=busy;
    el('network-hide').hidden=!details&&!busy;
    const overview=el('network-inventory'),list=el('network-addresses'),notice=el('network-notice');
    overview.replaceChildren();list.replaceChildren();
    if(!snapshot){
      notice.textContent=busy?'正在读取网络状态…':error?'网络查询请求失败，请确认管理员会话后重试。':'尚未读取网络状态。';
      renderDiagnostic();return;
    }
    const selected=snapshot.interface||'未配置';
    for(const [k,v] of [['监测接口',selected],['接口列表',snapshot.interfaces.map(i=>i.name+'（'+(i.administrativeUp?ifaceState[i.state]:'管理停用')+'）').join('、')||'无法确认'],
      ['公网 IPv6 候选',snapshot.candidateCount===null?'无法确认':String(snapshot.candidateCount)],
      ['Agent 访问目标',snapshot.service.service+' · HTTPS · 监测接口候选 IPv6 · 端口 '+(snapshot.service.port??'未配置')],
      ['最近检测',stamp(snapshot.checkedAt)],['最近有效检测',stamp(snapshot.lastValidAt)]])overview.append(line(doc,k,v));
    const change=snapshot.lastChange;
    const messages=[description({status:snapshot.state,reason:snapshot.reason})];
    if(change)messages.push(changes[change.kind]+'（+'+change.added+' / −'+change.removed+'，'+stamp(change.at)+'）。如地址改变，请检查证书地址匹配，不会自动修改证书或 Origin。');
    if(snapshot.recoveredAt)messages.push('最近查询恢复：'+stamp(snapshot.recoveredAt));
    if(snapshot.state==='normal'&&snapshot.candidateCount===0)messages.push('暂无稳定公网 IPv6 候选。');
    notice.textContent=messages.join(' · ');
    const source=details||snapshot;
    for(const row of source.addresses){
      const label='IPv'+row.family+' · '+types[row.type]+(row.temporary?' · 临时':'')+(row.deprecated?' · 弃用':'');
      const value=(details?row.address+'/'+row.prefixLength:'地址已隐藏 / '+row.prefixLength)+' · '+addressStatus[row.status]+(row.candidate?' · 公网候选':'');
      list.append(line(doc,label,value));
    }
    if(!source.addresses.length)list.append(line(doc,'地址',snapshot.state==='normal'?'无地址':'无法确认'));
    renderDiagnostic();
  }
  const model=createNetworkModel(api,render);
  el('network-reveal').addEventListener('click',()=>model.reveal());
  el('network-hide').addEventListener('click',()=>model.hide());
  el('network-refresh').addEventListener('click',()=>{model.hide();model.refresh();});
  doc.addEventListener('aam:page',event=>{
    active=event.detail==='network';if(active)model.refresh();else model.hide();
  });
  doc.addEventListener('visibilitychange',()=>{if(doc.hidden)model.hide();else if(active)model.refresh();});
  setInterval(()=>{if(active&&!doc.hidden)model.refresh();},30000);
  return {diagnostic(value,busy,error){diagnostic=value;checking=busy;diagError=error;renderDiagnostic();}};
}
