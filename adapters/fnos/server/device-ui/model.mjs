const validTime=value=>Number.isSafeInteger(value)&&value>0&&value<=8640000000000000;
const time=value=>validTime(value)?value:0;
function sorted(rows, timeOf) {
  return [...rows].sort((a,b)=>timeOf(b)-timeOf(a)||(a.ref<b.ref?-1:a.ref>b.ref?1:0));
}
export function sortSnapshot(snapshot) {
  return {...snapshot,
    pending:sorted(snapshot.pending,row=>time(row.requestedAt)),
    authorized:sorted(snapshot.authorized,row=>time(row.lastSeenAt)||time(row.approvedAt))};
}

export function createDeviceModel(api, notify, confirm, editNote) {
  let state=null, busy=false, unavailable=false, message=null, authorization=null;
  const emit=()=>notify({state,busy,unavailable,message,authorization});
  const allowed=(snapshot,action,ref)=>snapshot?.capabilities[action]===true &&
    (action==='revoke'?snapshot.authorized:snapshot.pending).some(row=>row.ref===ref);
  async function read() {
    try { state=sortSnapshot(await api.list()); authorization=state.authorization||null; unavailable=false; return true; }
    catch(error) { state=null; authorization=error.authorization||null; unavailable=true; return false; }
  }
  return {
    async refresh() {
      if (busy) return;
      busy=true;emit();
      try { await read(); } finally {busy=false;emit();}
    },
    async edit(ref) {
      const row=state?.authorized.find(r=>r.ref===ref);
      if(busy||unavailable||!row?.noteEditable||state.capabilities.revoke!==true||!editNote)return;
      const revision=state.revision;
      busy=true;message=null;emit();
      try {
        const value=await editNote(row);
        if(value===null)return;
        if(!await read()){message={outcome:'not_executed'};return;}
        if(state.revision!==revision||state.capabilities.revoke!==true||!state.authorized.some(r=>r.ref===ref&&r.noteEditable)){
          message={outcome:'conflict'};return;
        }
        try{message=await api.note(ref,revision,value);}
        catch{message={outcome:'note_unknown'};}
        await read();
      }finally{busy=false;emit();}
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
