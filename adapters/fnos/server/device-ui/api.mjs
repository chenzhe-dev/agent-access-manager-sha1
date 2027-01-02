// Same-origin AAM contract only. No credentials or upstream details in UI.
const BASE = '/app/codex-mobile-link/api/device-approval/v1';
const authorizationStates=['enabled','disabled','checking','error','needs_reauthorization'];
const readAuthorization=value=>authorizationStates.includes(value)?value:null;
const ACTIONS = ['approve', 'deny', 'revoke'];
export const hex = value => typeof value === 'string' && /^[a-f0-9]{64}$/.test(value);
const caps = value => value && ['list', ...ACTIONS].every(k => typeof value[k] === 'boolean');
const browsers=['unknown','chrome','edge','safari','firefox','opera','samsung'];
const timestamp = value => value === null || Number.isSafeInteger(value) && value > 0;
const types = ['unknown','android','ios','windows','mac','linux'];

export function parseList(body) {
  if (body?.ok !== true || !hex(body.revision) || !caps(body.capabilities) || !body.capabilities.list ||
      body.source !== 'persisted' || body.runtime !== 'unconfirmed' || !Number.isSafeInteger(body.observedAt))
    throw Error('invalid_listing');
  const seen = new Set();
  const rows = value => {
    if (!Array.isArray(value) || value.length > 256) throw Error('invalid_listing');
    return value.map(row => {
      if (!hex(row?.ref) || seen.has(row.ref) || !types.includes(row.deviceType) ||
          ![row.requestedAt,row.approvedAt,row.lastSeenAt].every(timestamp)) throw Error('invalid_listing');
      seen.add(row.ref);
      if (row.browserType!==undefined&&!browsers.includes(row.browserType)) throw Error('invalid_listing');
      if (row.note!==undefined&&row.note!==null&&(typeof row.note!=='string'||[...row.note].length>64)) throw Error('invalid_listing');
      if (row.noteEditable!==undefined&&typeof row.noteEditable!=='boolean') throw Error('invalid_listing');
      return {ref:row.ref,deviceType:row.deviceType,browserType:row.browserType||'unknown',
        note:row.note??null,noteEditable:row.noteEditable===true,requestedAt:row.requestedAt,approvedAt:row.approvedAt,lastSeenAt:row.lastSeenAt};
    });
  };
  if (![undefined,'legacy','live'].includes(body.mode) || ![undefined,'confirmed','pending'].includes(body.push))
    throw Error('invalid_listing');
  return {revision:body.revision,pending:rows(body.pending),authorized:rows(body.authorized),
    notesAvailable:body.notesAvailable===true,capabilities:body.capabilities,mode:body.mode || 'legacy',push:body.push,observedAt:body.observedAt};
}

export function classify(body, status, action) {
  const unknown = {outcome:'unknown',persistence:'unknown',runtime:'unknown',push:'unknown'};
  if ([400,403,409,413,415].includes(status)) return {outcome:'failed', conflict:status===409,
    persistence:'not_attempted',runtime:'not_attempted',push:'not_attempted'};
  if (body?.ok === true && status === 200 && body.outcome==='success' &&
      body.persistence==='confirmed' && body.runtime==='confirmed' &&
      body.push===(action==='approve'?'not_applicable':'confirmed'))
    return {outcome:'success',persistence:body.persistence,runtime:body.runtime,push:body.push};
  if (body?.ok === false && status===503 && body.outcome==='partial' &&
      ['confirmed','unknown'].includes(body.persistence) &&
      ['confirmed','unconfirmed','unknown'].includes(body.runtime) &&
      ['confirmed','pending','unknown','not_applicable'].includes(body.push))
    return {outcome:'partial',persistence:body.persistence,runtime:body.runtime,push:body.push};
  if (body?.ok===false && [503,504].includes(status) && ['failed','not_executed'].includes(body.outcome) &&
      body.persistence==='not_attempted' && body.runtime==='not_attempted')
    return {outcome:body.outcome,persistence:'not_attempted',runtime:'not_attempted',push:'not_attempted'};
  return unknown;
}

export function createApi(fetcher=fetch, timeout=10000) {
  async function request(path, payload) {
    const controller = new AbortController();
    const timer = setTimeout(()=>controller.abort(),timeout);
    try {
      const response = await fetcher(BASE+path,{cache:'no-store',credentials:'same-origin',redirect:'error',
        signal:controller.signal,...(payload?{method:'POST',headers:{'Content-Type':'application/json','X-AAM-Device-Action':'1'},
          body:JSON.stringify(payload)}:{})});
      let body;
      if (response.headers.get('content-type')?.startsWith('application/json')) body=await response.json();
      return {status:response.status,body};
    } finally { clearTimeout(timer); }
  }
  return {
    async list() {
      const [a,b] = await Promise.all([request('/devices'),request('/capabilities')]);
      if (a.status!==200 || b.status!==200 || b.body?.ok!==true || !caps(b.body.capabilities) ||
          !b.body.capabilities.list) {
        const error=Error('service_unavailable');
        error.authorization=readAuthorization(b.body?.authorization);
        if(error.authorization==='enabled')error.authorization='error';
        throw error;
      }
      const state=parseList(a.body);
      // Both reads must advertise permission; no legacy or unknown mode may open writes.
      state.capabilities=Object.fromEntries(['list',...ACTIONS].map(k=>[k,
        k==='list'||(state.mode==='live' && b.body.mode==='live' && state.capabilities[k] && b.body.capabilities[k])]));
      state.authorization=readAuthorization(b.body.authorization);
      if(state.authorization==='enabled'&&!ACTIONS.every(k=>state.capabilities[k]))state.authorization='error';
      if(state.authorization&&state.authorization!=='enabled')for(const key of ACTIONS)state.capabilities[key]=false;
      for(const row of state.authorized)row.noteEditable &&= state.capabilities.revoke===true;
      return state;
    },
    async note(ref,revision,note) {
      if (!hex(ref)||!hex(revision)||typeof note!=='string'||[...note].length>64) throw Error('invalid_request');
      try {
        const {body,status}=await request('/note',{ref,revision,note});
        if(status===200&&body?.ok===true&&body.outcome==='success')return {outcome:'note_saved'};
        if(status===409)return {outcome:'conflict'};
        if([400,403,413,415].includes(status)||body?.outcome==='not_executed')return {outcome:'note_rejected'};
      } catch { /* unknown, no retry */ }
      return {outcome:'note_unknown'};
    },
    async mutate(action,ref,revision) {
      if (!ACTIONS.includes(action)||!hex(ref)||!hex(revision)) throw Error('invalid_request');
      try { const result=await request('/'+action,{ref,revision}); return classify(result.body,result.status,action); }
      catch { return classify(null,0,action); }
    }
  };
}
