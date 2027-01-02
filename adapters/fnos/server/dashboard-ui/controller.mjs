import {createAccessApi} from './api.mjs';
import {createAccessModel} from './access-model.mjs';
import {createNavigation} from './navigation.mjs';
import {createNetworkView} from '../network-ui/view.mjs';
const el=id=>document.getElementById(id);
const api=createAccessApi();
const network=createNetworkView(document);
const url=el('url'), link=el('open'), copy=el('copy');
const healthText={unchecked:'尚未检查',checking:'正在检查连接…',ready:'HTTPS / WebSocket 已就绪',
  unready:'连接尚未就绪',error:'连接检查失败'};
const model=createAccessModel(api,state=>{
  network.diagnostic(state.diagnostic,state.busy,state.health==='error');
  if(!state.busy)document.dispatchEvent(new CustomEvent('aam:diagnostic',{detail:state.diagnostic}));
  url.value=state.url||'';
  url.hidden=copy.hidden=link.hidden=!state.url;
  copy.disabled=!state.url;
  if(state.url)link.href=state.url;else link.removeAttribute('href');
  el('refresh').disabled=state.busy;
  el('hide-address').hidden=!state.url&&!state.busy;
  el('status').textContent=state.message;
  for(const id of ['overview-health','certificate-health'])
    el(id).textContent=healthText[state.health]+(state.detail?' · '+state.detail:'');
  el('network-check').disabled=el('certificate-check').disabled=state.busy;
  el('certificate-repair').disabled=state.busy||!state.repairable;
});
createNavigation(document, page=>{
  if(page!=='overview'&&page!=='network')model.hide();
  document.dispatchEvent(new CustomEvent('aam:page',{detail:page}));
});
el('refresh').addEventListener('click',()=>model.view());
el('hide-address').addEventListener('click',()=>model.hide());
el('network-check').addEventListener('click',()=>model.check());
el('certificate-check').addEventListener('click',()=>model.check());
el('certificate-repair').addEventListener('click',()=>{
  if(window.confirm('修复可能替换 Codex Mobile 证书及 Origin 白名单，重载或重启服务，并使生产审批许可失效。确认执行已配置的修复操作？'))model.repair();
});
copy.addEventListener('click',async()=>{
  if(!url.value)return;
  try {await navigator.clipboard.writeText(url.value);}
  catch {
    if(!url.value)return;
    url.focus();url.select();url.setSelectionRange(0,url.value.length);
    if(!document.execCommand('copy')){el('status').textContent='地址已选中，请手动复制。';return;}
  }
  if(url.value)el('status').textContent='已复制';
});
const tokenButton=el('copy-token'), tokenStatus=el('token-status');
tokenButton.addEventListener('click',async()=>{
  tokenButton.disabled=true;tokenStatus.textContent='正在读取口令…';
  try {
    const token=await api.token();
    try {await navigator.clipboard.writeText(token);}
    catch {
      const input=document.createElement('textarea');
      input.value=token;input.style.position='fixed';input.style.opacity='0';
      document.body.append(input);input.select();
      try {if(!document.execCommand('copy'))throw Error();}
      finally {input.remove();}
    }
    tokenStatus.textContent='口令已复制';
  } catch {tokenStatus.textContent='复制失败，请确认已使用飞牛管理员账号登录 HTTPS 页面，或稍后重试。';}
  finally {tokenButton.disabled=false;}
});
model.check();
