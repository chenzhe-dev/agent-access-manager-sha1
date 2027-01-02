import {createCertificateApi} from './api.mjs';
import {createCertificateView} from './view.mjs';
import {createAlertModel} from './alerts.mjs';
import {createNetworkApi} from '../network-ui/api.mjs';
const doc=document,el=id=>doc.getElementById(id);
const api=createCertificateApi(),network=createNetworkApi(),view=createCertificateView(doc);
const update=createAlertModel(rows=>view.alerts(rows));
let active=false,polling=false,detailBusy=false,previewGeneration=0;
async function details(){
  if(!active||detailBusy)return;
  detailBusy=true;
  try{const result=await api.details();if(active)view.report(result);}
  catch{if(active)view.report(null);}
  finally{detailBusy=false;}
}
async function poll(){
  if(polling||doc.hidden)return;
  polling=true;
  try{
    const [n,c]=await Promise.allSettled([network.status(),api.status()]);
    update({network:n.status==='fulfilled'?n.value:null,certificate:c.status==='fulfilled'?c.value.report:null});
    await details();
  }finally{polling=false;}
}
doc.addEventListener('aam:diagnostic',e=>update({diagnostic:e.detail}));
doc.addEventListener('aam:authorization',e=>update(e.detail));
doc.addEventListener('aam:page',e=>{
  active=e.detail==='certificates';
  if(active)details();
  else{previewGeneration++;view.preview(null);view.report(null);el('certificate-file').value='';el('certificate-import-status').textContent='';}
  poll();
});
el('certificate-check-now').addEventListener('click',async()=>{
  el('certificate-check-now').disabled=true;
  try{await api.check();await details();await poll();}
  catch{el('certificate-status').textContent='检查请求未成功，请稍后重试。';el('certificate-check-now').disabled=false;}
});
el('certificate-file').addEventListener('change',async()=>{
  const file=el('certificate-file').files[0],generation=++previewGeneration;view.preview(null);
  if(!file)return;
  el('certificate-import-status').textContent='正在解析公开证书…';
  try{const data=await api.inspect(file);if(active&&generation===previewGeneration){view.preview(data);el('certificate-import-status').textContent='仅预览，未保存文件或更新信任。';}}
  catch{if(active&&generation===previewGeneration)el('certificate-import-status').textContent='无法解析：仅接受单张公开 CER/PEM 证书，最大 64 KiB。';}
  finally{if(generation===previewGeneration)el('certificate-file').value='';}
});
el('certificate-clear').addEventListener('click',()=>{previewGeneration++;el('certificate-file').value='';view.preview(null);el('certificate-import-status').textContent='';});
for(const format of ['cer','pem'])el('certificate-'+format).addEventListener('click',async()=>{
  try{
    const blob=await api.download(format),url=URL.createObjectURL(blob),a=doc.createElement('a');
    a.href=url;a.download='aam-public-root-ca.'+format;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  }catch{el('certificate-status').textContent='公开根 CA 下载不可用，请核验管理员配置及指纹。';}
});
doc.addEventListener('visibilitychange',()=>{if(!doc.hidden)poll();});
setInterval(poll,30000);
// Faster cached reads only during a manual certificate check; no extra TLS probes.
setInterval(()=>{if(active&&!doc.hidden&&el('certificate-check-now').disabled)details();},2000);poll();
