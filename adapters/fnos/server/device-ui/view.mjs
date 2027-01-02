const authorizationLabel={
  enabled:'设备审批已启用',
  disabled:'设备审批未启用 · 管理员可通过本机工具授权',
  checking:'正在核验授权 · 当前只读',
  error:'授权条件异常，当前只读 · 请检查服务、TLS 和恢复状态',
  needs_reauthorization:'需要管理员重新授权 · 请核对版本、指纹及配置'
};
export function authorizationText(value){return authorizationLabel[value]||null;}
const typeLabel={android:'Android',ios:'iOS',windows:'Windows',mac:'Mac',linux:'Linux',unknown:'未知类型（上游无可识别信息）'};
const browserLabel={unknown:'未知浏览器',chrome:'Chrome',edge:'Edge',safari:'Safari',firefox:'Firefox',opera:'Opera',samsung:'Samsung Internet'};
const actions={approve:'批准',deny:'拒绝',revoke:'撤销授权'};
const resultText={note_saved:'备注已保存。',note_rejected:'备注未保存，请检查输入或权限。',note_unknown:'备注保存结果不确定，请刷新核对，不要直接重试。',success:'操作已确认完成。',failed:'请求未通过，未执行操作。',not_executed:'操作未执行，请检查当前能力或服务状态。',
  partial:'操作部分完成，请查看各项结果并核对当前列表。不要直接重试。',unknown:'操作结果未知，请核对当前列表，不要直接重试。',
  conflict:'设备状态或权限已变化，列表已重新读取。请重新确认后操作。'};
const dimension={confirmed:'已确认',unknown:'未知',unconfirmed:'未确认',pending:'待清理',not_applicable:'不适用',not_attempted:'未尝试'};
function time(value){return !Number.isSafeInteger(value)||value<=0||value>8640000000000000?'—':new Date(value).toLocaleString('zh-CN',{hour12:false});}
function node(tag,text,cls){const el=document.createElement(tag);if(text!==undefined)el.textContent=text;if(cls)el.className=cls;return el;}
export function createView(root, operate, edit) {
  const el=id=>root.querySelector('#'+id);
  function rows(target,records,state,busy,pending) {
    target.replaceChildren();
    if (!records.length) {target.append(node('p',pending?'暂无待审批设备。':'暂无已授权设备。','device-empty'));return;}
    for(const record of records) {
      const item=node('li',undefined,'device-row');
      const details=node('div',undefined,'device-details');
      if(!pending&&record.note)details.append(node('strong',record.note,'device-note'));
      details.append(node('strong',typeLabel[record.deviceType]+' · '+(browserLabel[record.browserType]||browserLabel.unknown)),node('span','引用 '+record.ref.slice(0,12)+'…','device-ref'),
        node('span',(pending?'申请时间：':'首次授权时间：')+time(pending?record.requestedAt:record.approvedAt),'device-meta'));
      if(!pending){
        details.append(node('span','最近记录：'+time(record.lastSeenAt),'device-meta'));
        if(!record.noteEditable&&state.capabilities.revoke===true)
          details.append(node('span','备注暂不可编辑（缺少可靠授权标识或存储不可用）','device-meta'));
      }
      const buttons=node('div',undefined,'device-actions');
      for(const action of pending?['approve','deny']:['revoke']){
        const button=node('button',actions[action],action==='approve'?'device-primary':'device-danger');
        button.type='button';button.disabled=busy||state.capabilities[action]!==true;
        button.addEventListener('click',()=>operate(action,record.ref));buttons.append(button);
      }
      if(!pending&&record.noteEditable){
        const button=node('button',record.note?'编辑备注':'添加备注');
        button.type='button';button.disabled=busy||state.capabilities.revoke!==true;
        button.addEventListener('click',()=>edit(record.ref));buttons.append(button);
      }
      item.append(details,buttons);target.append(item);
    }
  }
  return ({state,busy,unavailable,message,authorization})=>{
    el('device-refresh').disabled=busy;
    el('device-pending-count').textContent=state?String(state.pending.length):'—';
    el('device-authorized-count').textContent=state?String(state.authorized.length):'—';
    el('device-state').textContent=(authorizationText(authorization)?authorizationText(authorization)+(unavailable?' · 设备列表暂不可用':''):null)||(unavailable?'设备服务暂不可用，请刷新重试。':!state?'正在读取设备状态…':
      (state.mode==='legacy'?'原版兼容 · 只读模式':
        ['approve','deny','revoke'].some(k=>state.capabilities[k])?'管理接口可用 · 按权限操作':'只读模式 · 写操作未开放'));
    el('device-updated').textContent=state?'数据读取：'+time(state.observedAt)+(state.push==='pending'?' · 推送清理待完成':'')+(state.notesAvailable===false?' · 备注存储不可用':''):'';
    if(state){rows(el('device-pending'),state.pending,state,busy,true);rows(el('device-authorized'),state.authorized,state,busy,false);}
    else {el('device-pending').replaceChildren();el('device-authorized').replaceChildren();}
    el('device-result').replaceChildren();
    if(message){
      el('device-result').append(node('p',resultText[message.outcome]||resultText.unknown));
      if(['partial','unknown','success'].includes(message.outcome)){
        el('device-result').append(node('p','持久化：'+(dimension[message.persistence]||'未知')+
          '；运行态：'+(dimension[message.runtime]||'未知')+'；推送清理：'+(dimension[message.push]||'未知')));
      }
    }
    root.setAttribute('aria-busy',String(busy));
  };
}


export function renderDeviceSummary(document,{state,unavailable,authorization}) {
  const el=id=>document.getElementById(id);
  el('overview-devices').textContent=state?
    `待审批 ${state.pending.length} · 已授权 ${state.authorized.length}`:
    unavailable?'设备服务暂不可用':'正在读取设备状态…';
  const capability=authorizationText(authorization)||(!state?(unavailable?'管理能力未知':'正在读取管理能力…'):
    state.mode==='legacy'?'原版兼容 · 只读模式':
    ['approve','deny','revoke'].some(k=>state.capabilities[k])?'管理接口可用 · 按权限操作':'只读模式 · 写操作未开放');
  el('overview-capability').textContent=capability;
  el('settings-capability').textContent=capability;
}
