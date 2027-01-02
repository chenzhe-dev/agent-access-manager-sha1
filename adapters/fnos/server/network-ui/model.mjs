// Address details are only loaded on explicit action and never survive navigation,
// query failure, or a changed observation. No persistent browser storage.
export function createNetworkModel(api, render){
  let state={snapshot:null,busy:false,error:false,details:null}, generation=0;
  const update=patch=>{state={...state,...patch};render(state);};
  function hide(){generation++;update({details:null});}
  async function run(reveal){
    if(state.busy)return;
    const token=++generation;
    update({busy:true,error:false,...(reveal?{details:null}:{})});
    try{
      const result=await (reveal?api.reveal():api.status());
      const {addresses,...rest}=result;
      const masked={...rest,revealed:false,addresses:addresses.map(({address,...row})=>row)};
      const details=reveal&&token===generation?result:
        state.details&&state.details.checkedAt===result.checkedAt&&result.state==='normal'?state.details:null;
      update({snapshot:masked,details});
    }catch{update({snapshot:null,details:null,error:true});}
    finally{update({busy:false});}
  }
  return {refresh:()=>run(false),reveal:()=>run(true),hide};
}
