// Single current-state projection. IDs are stable and no historical warnings
// are appended repeatedly. No addresses, raw certificate names or secrets.
const labels={fnos:'飞牛管理 HTTPS',agent:'Codex Mobile HTTPS'};
const certMessages={certificate_unknown:['warning','无法取得实际证书'],chain_unknown:['warning','信任链无法确认'],
  chain_failed:['error','信任链验证失败'],expired:['error','证书已过期'],not_yet_valid:['error','证书尚未生效'],
  expires_7:['error','证书将在 7 天内到期'],expires_30:['warning','证书将在 30 天内到期'],
  san_mismatch:['error','证书 SAN 与检查地址不匹配']};
export function deriveAlerts({network,diagnostic,certificate,authorization,deviceUnavailable}){
  const rows=new Map();
  function add(id,level,message,page){rows.set(id,{id,level,message,page});}
  if(network===null)add('network_unknown','warning','网络状态无法确认','network');
  if(network?.state==='abnormal'||network?.state==='normal'&&network.candidateCount===0)add('network_unavailable','error','网络接口或稳定公网 IPv6 候选不可用','network');
  if(network?.state==='unknown')add('network_unknown','warning','网络地址查询无法确认','network');
  const changed=network?.lastChange?.at||0;
  const recovered=network?.recoveredAt||0;
  const staleAt=Math.max(changed,recovered);
  if(changed&&(!diagnostic||diagnostic.checkedAt<changed||!certificate||certificate.networkCheckedAt<changed))
    add('ipv6_change','warning','公网 IPv6 候选发生变化，请重新检查连接和证书','network');
  if(diagnostic&&diagnostic.checkedAt>=staleAt&&network?.state==='normal'){
    for(const [stage,message] of Object.entries({tcp:'Agent TCP 连接失败',tls:'HTTPS TLS 验证异常',https:'HTTPS 响应异常',websocket:'WebSocket 升级异常'}))
      if(diagnostic.stages?.[stage]?.status==='abnormal')add('connection_'+stage,'error',message,'network');
    if(diagnostic.certificateFailures&&!rows.has('connection_tls'))add('connection_tls','error','部分候选证书校验失败','certificates');
  }else if(diagnostic===null||diagnostic&&diagnostic.checkedAt<staleAt)add('diagnostic_unknown','warning','连接状态需要重新确认','network');
  if(certificate===null)add('certificate_unknown','warning','证书检查结果无法确认','certificates');
  if(certificate?.publicRoot==='unavailable')add('root_unavailable','warning','配置的公开根 CA 不可用或指纹不符','certificates');
  for(const service of certificate?.services||[]){
    if(service.service==='agent'&&certificate.networkCheckedAt<staleAt){
      add('agent_certificate_stale','warning','Agent 证书检查早于当前网络状态','certificates');continue;
    }
    for(const code of service.codes||[]){
      if(!certMessages[code]||!labels[service.service])continue;
      const [level,message]=certMessages[code];
      add(service.service+'_'+code,level,labels[service.service]+'：'+message,'certificates');
    }
  }
  if(deviceUnavailable&&authorization!=='error'&&authorization!=='needs_reauthorization')add('device_unknown','warning','设备授权状态无法确认','devices');
  if(authorization==='error'||authorization==='needs_reauthorization')
    add('authorization','error',authorization==='error'?'生产写门禁核验异常':'生产设备审批需要重新授权','devices');
  return [...rows.values()];
}

export function createAlertModel(render){
  let state={},previous='';
  return patch=>{
    state={...state,...patch};
    const rows=deriveAlerts(state),key=JSON.stringify(rows);
    if(key!==previous){previous=key;render(rows);}
  };
}
