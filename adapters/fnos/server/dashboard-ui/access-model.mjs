// The health check never retains the URL; only an explicit view request may reveal it.
export function createAccessModel(api, notify, sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms))) {
  let state={url:null,busy:false,health:'unchecked',repairable:false,detail:'',message:'地址默认隐藏。',diagnostic:null};
  let reveal=false;
  const update=patch=>{state={...state,...patch};notify(state);};
  async function run(mode) {
    if(state.busy)return;
    reveal=mode==='view';
    update({url:null,busy:true,health:'checking',repairable:false,detail:'',message:mode==='repair'?'正在请求修复…':'正在检查连接…'});
    try {
      let repairAccepted=true;
      if(mode==='repair')repairAccepted=await api.repair();
      let result=await api.check(mode==='view');
      if(mode==='repair'&&repairAccepted){
        for(let attempt=0;attempt<20&&result.repairable;attempt++){await sleep(2000);result=await api.check();}
      }
      if(result.ready||result.url){
        const detail=mode==='repair'?(repairAccepted?'修复请求后联合连接检查已就绪。':'修复请求未被接受；当前联合连接检查已就绪。'):'';
        update({url:reveal?result.url||null:null,diagnostic:result.diagnostic||null,health:'ready',detail,message:detail||(reveal?'':'连接已就绪，地址保持隐藏。')});
      } else {
        const detail=result.error+(mode==='repair'&&!repairAccepted?' 修复服务不可用或未接受请求。':result.repairable?' 请在证书管理中检查并按需修复。':'');
        update({diagnostic:result.diagnostic||null,health:'unready',repairable:result.repairable===true,message:detail,detail});
      }
    } catch {
      update({url:null,diagnostic:null,health:'error',repairable:false,message:'读取失败，请确认已用飞牛管理员账号登录后重试。',detail:'读取失败，请确认已用飞牛管理员账号登录后重试。'});
    } finally {reveal=false;update({busy:false});}
  }
  return {
    check:()=>run('check'), view:()=>run('view'), repair:()=>run('repair'),
    hide(){reveal=false;update({url:null,message:state.busy?'正在检查连接，地址将保持隐藏。':'地址已隐藏。'});},
  };
}
