export type JobEvent = {seq:number;event:string;data:{state:string;step_key?:string}}
export function subscribeJob(id:string,onEvent:(e:JobEvent)=>void,onDisconnect?:()=>void,after=0) {
  let live=true,cursor=after
  const source=new EventSource(`/api/v1/jobs/${encodeURIComponent(id)}/events?after=${after}`)
  source.addEventListener('job',(event)=>{
    if(!live)return
    try{
      const data=JSON.parse((event as MessageEvent).data) as JobEvent
      if(!Number.isInteger(data.seq)||data.seq<=cursor)return
      cursor=data.seq;onEvent(data)
    }catch{onDisconnect?.()}
  })
  source.onerror=()=>{if(live)onDisconnect?.()}
  return()=>{live=false;source.close()}
}
