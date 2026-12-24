export function createDeviceModel(api, notify, confirm) {
  let state=null, busy=false, unavailable=false, message=null;
  const emit=()=>notify({state,busy,unavailable,message});
  const allowed=(snapshot,action,ref)=>snapshot?.capabilities[action]===true &&
    (action==='revoke'?snapshot.authorized:snapshot.pending).some(row=>row.ref===ref);
  async function read() {
    try { state=await api.list(); unavailable=false; return true; }
    catch { state=null; unavailable=true; return false; }
  }
  return {
    async refresh() {
      if (busy) return;
      busy=true;emit();
      try { await read(); } finally {busy=false;emit();}
    },
    async operate(action,ref) {
      if (busy || unavailable || !allowed(state,action,ref)) return;
      const revision=state.revision;
      busy=true;message=null;emit();
      try {
        if (action!=='approve' && !await confirm(action,ref)) return;
        // Re-read immediately before submitting. Changed snapshot requires a new user decision.
        if (!await read()) {message={outcome:'not_executed'};return;}
        if (state.revision!==revision || !allowed(state,action,ref)) {
          message={outcome:'conflict'};return;
        }
        try { message=await api.mutate(action,ref,state.revision); }
        catch { message={outcome:'unknown',persistence:'unknown',runtime:'unknown',push:'unknown'}; }
        if (message.conflict) message={...message,outcome:'conflict'};
        // Only GET after any result. No mutation retry, no optimistic updates.
        await read();
      } finally {busy=false;emit();}
    }
  };
}
