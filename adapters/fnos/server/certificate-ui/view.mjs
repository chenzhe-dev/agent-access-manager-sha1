const states={valid:'有效期内',expired:'已过期',not_yet_valid:'尚未生效',verified:'验证通过',failed:'验证失败',unknown:'无法确认',observed:'已取得实际证书',not_configured:'未配置',unavailable:'不可用',available:'可下载',checked:'已检查'};
const types={root_ca:'自签名根 CA',ca:'CA 证书（非已验证自签根）',leaf:'叶证书'};
const time=v=>Number.isSafeInteger(v)?new Date(v).toLocaleString():'未知';
const match=v=>v===true?'匹配':v===false?'不匹配':'未知';
const label={fnos:'飞牛管理服务',agent:'Codex Mobile'};
// Display-only comparison against the currently observed certificate. Never
// use the browser address to choose a backend target or authorize a connection.
export function currentAddressMatch(cert,location){
  if(!cert||location?.protocol!=='https:'||!location.hostname)return null;
  const host=location.hostname.toLowerCase().replace(/\.$/,'');
  if(host.startsWith('[')){
    try{return (cert.san?.ipv6||[]).some(value=>new URL('https://['+value+']').hostname===host);}
    catch{return null;}
  }
  if(/^[0-9.]+$/.test(host))return (cert.san?.ipv4||[]).includes(host);
  return (cert.san?.dns||[]).some(value=>{
    const pattern=value.toLowerCase().replace(/\.$/,'');
    return pattern===host||pattern.startsWith('*.')&&pattern.indexOf('*',1)===-1&&host.split('.').length===pattern.split('.').length&&host.split('.').slice(1).join('.')===pattern.slice(2);
  });
}
export function createCertificateView(doc){
  const el=id=>doc.getElementById(id);
  const node=(tag,text)=>{const e=doc.createElement(tag);e.textContent=text;return e;};
  function value(dl,key,text){const row=doc.createElement('div');row.append(node('dt',key),node('dd',String(text??'未知')));dl.append(row);}
  function card(root,title,cert){
    root.append(node('h3',title));
    if(!cert){root.append(node('p','证书信息未知'));return;}
    const dl=doc.createElement('dl');dl.className='network-list';
    for(const [key,text] of Object.entries({'主体':cert.subject,'签发机构':cert.issuer,'类型':types[cert.type]||'未知','生效时间':time(cert.notBefore),'到期时间':time(cert.notAfter),
      '有效期状态':states[cert.validity],'剩余天数':cert.daysRemaining,'SHA-256':cert.sha256,'IPv4 SAN':cert.san?.ipv4?.join('、')||'无',
      'IPv6 SAN':cert.san?.ipv6?.join('、')||'无','DNS SAN':cert.san?.dns?.join('、')||'无','Key Usage':cert.keyUsage,'Extended Key Usage':cert.extendedKeyUsage,
      '服务器认证用途':cert.serverAuth?'适用（仍需验证链及 SAN）':'不适用'}))value(dl,key,text);
    root.append(dl);
  }
  return {
    report(data){
      const target=el('certificate-details'),root=el('certificate-root');target.replaceChildren();root.replaceChildren();
      const report=data?.report;
      el('certificate-status').textContent=data?.checking?'正在检查…':report?'最近检查：'+time(report.checkedAt):'证书检查结果无法确认';
      el('certificate-check-now').disabled=data?.checking===true;
      for(const service of report?.services||[]){
        target.append(node('h3',label[service.service]||'服务'));
        if(!service.targets?.length)target.append(node('p',states[service.state]||'未知'));
        for(const item of service.targets||[]){
          const host=item.target.includes(':')?'['+item.target+']':item.target;
          card(target,'实际服务返回 · '+host+':'+item.port,item.certificate);
          const dl=doc.createElement('dl');dl.className='network-list';
          value(dl,'检查时间',time(item.checkedAt));value(dl,'SAN 匹配',match(item.sanMatch));
          value(dl,'信任链',states[item.chain]||'未知');value(dl,'验证使用',item.trustScope==='nas_system'?'NAS 系统信任':'Agent 配置的公开 CA');
          value(dl,'当前终端信任','未知；请以浏览器/终端实际验证为准');
          if(service.service==='fnos'){
            const actual='https://'+host+(item.port===443?'':':'+item.port);
            value(dl,'当前页面 Origin',doc.location?.origin===actual?'与检查入口一致':'与检查入口不同或未知；请核对管理员配置');
            value(dl,'当前页面地址与该观察证书 SAN（仅比对）',match(currentAddressMatch(item.certificate,doc.location)));
          }
          target.append(dl);
        }
      }
      const ca=report?.publicRoot;root.append(node('p',ca?states[ca.state]||'未知':'未确认'));
      if(ca?.state==='available')card(root,'已审核公开根 CA 文件',ca.certificate);
      for(const id of ['certificate-cer','certificate-pem'])el(id).disabled=ca?.state!=='available';
    },
    preview(data){
      const root=el('certificate-preview');root.replaceChildren();
      if(!data)return;
      card(root,'导入文件（仅解析预览，未安装信任）',data.certificate);
      for(const item of data.relations||[])root.append(node('p',(label[item.service]||'服务')+'：'+(item.sameAsPresented?'与服务证书指纹一致':'与服务证书指纹不同或未取得证书')+'；SAN '+match(item.sanMatch)));
    },
    alerts(rows){
      const root=el('overview-alerts');root.replaceChildren();
      if(!rows.length){root.append(node('p','当前已返回的检查结果无异常提醒；未配置或未确认项目请在相应模块查看。'));return;}
      for(const row of rows){
        const li=doc.createElement('li'),btn=node('button','前往处理');btn.type='button';
        btn.addEventListener('click',()=>doc.querySelector('[data-page="'+row.page+'"]')?.click());
        li.append(node('span',(row.level==='error'?'异常：':'提醒：')+row.message),btn);root.append(li);
      }
    }
  };
}
