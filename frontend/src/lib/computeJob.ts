import {api,post} from './http'
import {subscribeJob} from './jobEvents'
export type ComputeJob={id:string;state:string;error_code:string|null;result:{artifact_id?:string;export_id?:string};event_seq:number}
const terminal=new Set(['succeeded','failed','partial_failed','needs_check','cancelled','needs_local_file'])
export async function computeJob(path:string,body:unknown,signal:AbortSignal,onStage:(job:ComputeJob)=>void,options:{stablePrefix?:string;allowPartial?:boolean}={}):Promise<ComputeJob>{
  const quote=await post<{id:string;requests:number;input_hash:string}>(path,body,{signal})
  if(quote.requests!==0)throw new Error('此媒体操作不应包含云模型请求，请重新检查')
  if(options.stablePrefix&&!/^[a-f0-9]{64}$/.test(quote.input_hash))throw new Error('任务输入指纹缺失')
  const job=await post<ComputeJob>('/jobs',{quote_id:quote.id},{signal,headers:{'Idempotency-Key':options.stablePrefix?options.stablePrefix+quote.input_hash:'media:'+quote.id}})
  signal.throwIfAborted();onStage(job)
  const accepted=(state:string)=>state==='succeeded'||(options.allowPartial&&state==='partial_failed')
  if(terminal.has(job.state)){if(!accepted(job.state))throw new Error('处理未完成：'+job.state);return job}
  await new Promise<void>((resolve,reject)=>{
    let closed=false;let stop=()=>{}
    function clean(){closed=true;stop();signal.removeEventListener('abort',abort)}
    function abort(){clean();reject(signal.reason||new DOMException('已停止等待','AbortError'))}
    signal.addEventListener('abort',abort,{once:true})
    stop=subscribeJob(job.id,event=>{if(closed)return;onStage({...job,state:event.data.state,event_seq:event.seq});if(terminal.has(event.data.state)){clean();resolve()}},()=>{},job.event_seq)
    if(closed)stop()
    if(signal.aborted)abort()
  })
  const final=await api<ComputeJob>(`/jobs/${job.id}`,{signal})
  if(!accepted(final.state))throw new Error(final.state==='cancelled'?'处理已取消':'处理未完成，请在任务中查看：'+(final.error_code||final.state))
  return final
}
