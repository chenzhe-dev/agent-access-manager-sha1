import {createApi} from './api.mjs';
import {createDeviceModel} from './model.mjs';
import {createView,renderDeviceSummary} from './view.mjs';

const root=document.querySelector('#device-management');
const dialog=root.querySelector('#device-confirm');
function confirm(action,ref){
  dialog.querySelector('p').textContent=(action==='deny'?'拒绝待审批设备':'撤销已授权设备')+'（引用 '+ref.slice(0,12)+'…）？';
  return new Promise(resolve=>{
    dialog.returnValue='cancel';
    dialog.addEventListener('close',()=>resolve(dialog.returnValue==='confirm'),{once:true});
    dialog.showModal();
  });
}
const noteDialog=root.querySelector('#device-note-dialog');
function editNote(row){
  const input=noteDialog.querySelector('input');
  input.value=row.note||'';
  return new Promise(resolve=>{
    noteDialog.returnValue='cancel';
    noteDialog.addEventListener('close',()=>resolve(noteDialog.returnValue==='confirm'?input.value:null),{once:true});
    noteDialog.showModal();
  });
}
noteDialog.querySelector('#device-note-clear').addEventListener('click',()=>{noteDialog.querySelector('input').value='';});
const render=createView(root,(action,ref)=>model.operate(action,ref),ref=>model.edit(ref));
const model=createDeviceModel(createApi(),state=>{render(state);renderDeviceSummary(document,state);if(!state.busy)document.dispatchEvent(new CustomEvent('aam:authorization',{detail:{authorization:state.authorization,deviceUnavailable:state.unavailable}}));},confirm,editNote);
document.addEventListener('aam:page',event=>{if(event.detail==='devices')model.refresh();});
root.querySelector('#device-refresh').addEventListener('click',()=>model.refresh());
document.addEventListener('visibilitychange',()=>{if(!document.hidden)model.refresh();});
setInterval(()=>{if(!document.hidden)model.refresh();},30000);
model.refresh();
