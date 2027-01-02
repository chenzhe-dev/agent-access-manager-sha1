const BASE='/app/codex-mobile-link/api/certificates/v1';
export function createCertificateApi(fetcher=fetch,timeout=10000){
  async function request(path,{method='GET',body,kind='json'}={}){
    const abort=new AbortController(),timer=setTimeout(()=>abort.abort(),timeout);
    try{
      const response=await fetcher(BASE+path,{method,body,credentials:'same-origin',cache:'no-store',
        redirect:'error',signal:abort.signal,headers:{'X-AAM-Certificate-Action':'1',...(body?{'Content-Type':'application/octet-stream'}:{})}});
      if(kind==='empty'&&response.status===202)return;
      if(response.status!==200)throw Error('certificate_unavailable');
      const mime=response.headers.get('content-type')||'';
      if(kind==='blob'){
        if(!['application/pkix-cert','application/x-pem-file'].includes(mime))throw Error('invalid_certificate');
        const blob=await response.blob();if(!blob.size||blob.size>98304)throw Error('invalid_certificate');
        return blob;
      }
      if(!mime.startsWith('application/json'))throw Error('invalid_certificate_response');
      return await response.json();
    }finally{clearTimeout(timer);}
  }
  return {status:()=>request('/status'),details:()=>request('/details'),
    check:()=>request('/check',{method:'POST',kind:'empty'}),
    inspect:file=>{if(!file.size||file.size>65536)throw Error('invalid_certificate_size');return request('/inspect',{method:'POST',body:file});},
    download:format=>{if(!['cer','pem'].includes(format))throw Error('invalid_format');return request('/root.'+format,{kind:'blob'});}};
}
