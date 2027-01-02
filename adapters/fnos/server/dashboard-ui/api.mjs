import {createNetworkApi,parseDiagnostic} from '../network-ui/api.mjs';
const BASE='/app/codex-mobile-link';
export function createAccessApi(fetcher=fetch, timeout=10000) {
  async function request(path, post=false) {
    const abort=new AbortController();
    const timer=setTimeout(()=>abort.abort(),timeout);
    try {
      const response=await fetcher(BASE+path,{cache:'no-store',credentials:'same-origin',redirect:'error',signal:abort.signal,
        ...(post?{method:'POST',headers:{'X-Codex-Link-Repair':'1'}}:{})});
      if(post && path==='/repair') return response.status===202;
      if(path==='/copy-token'){
        if(!response.ok||!response.headers.get('content-type')?.startsWith('text/plain'))throw Error('token_unavailable');
        const token=await response.text();
        if(!token)throw Error('token_unavailable');
        return token;
      }
      if(!response.headers.get('content-type')?.startsWith('application/json'))throw Error('invalid_response');
      const result=await response.json();
      if(response.status===200&&typeof result?.url==='string'){
        const url=new URL(result.url);
        if(url.protocol!=='https:'||!url.hostname.startsWith('[')||url.username||url.password||
          url.pathname!=='/'||url.search||url.hash)throw Error('invalid_address');
        const diagnostic=parseDiagnostic(result.diagnostic);
        if(!diagnostic.ready||Number(url.port||443)!==diagnostic.service.port)throw Error('invalid_address');
        return {url:url.href,ready:true,diagnostic};
      }
      if(response.status===503&&typeof result?.error==='string'){
        const diagnostic=parseDiagnostic(result.diagnostic);
        if(diagnostic.ready)throw Error('invalid_response');
        return {error:result.error,repairable:diagnostic.repairable,diagnostic};
      }
      throw Error('invalid_response');
    } finally {clearTimeout(timer);}
  }
  const network=createNetworkApi(fetcher,timeout);
  return {check:async(reveal=false)=>{
    if(reveal)return request('/current');
    const diagnostic=await network.diagnostic();
    return {ready:diagnostic.ready,diagnostic,repairable:diagnostic.repairable,
      error:diagnostic.ready?'':'连接未就绪或无法确认，请查看网络诊断。'};
  }, repair:()=>request('/repair',true), token:()=>request('/copy-token',true)};
}
