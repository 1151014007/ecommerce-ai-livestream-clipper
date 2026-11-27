export type JobEvent = {seq:number;event:string;data:{state:string;step_key?:string}}
export function subscribeJob(id:string,onEvent:(e:JobEvent)=>void,onDisconnect?:()=>void,after=0) {
  let live=true,cursor=after
  const source=new EventSource(`/api/v1/jobs/${encodeURIComponent(id)}/events?after=${after}`)
  const stop=()=>{if(!live)return;live=false;source.close()}
  source.addEventListener('job',(event)=>{
    if(!live)return
    try{
      const data=JSON.parse((event as MessageEvent).data) as JobEvent
      if(!Number.isInteger(data.seq)||data.seq<=cursor)return
      cursor=data.seq;onEvent(data)
      if(['succeeded','failed','cancelled','partial_failed','needs_check','needs_local_file'].includes(data.data.state))stop()
    }catch{onDisconnect?.()}
  })
  source.onerror=()=>{if(live)onDisconnect?.()}
  return stop
}
