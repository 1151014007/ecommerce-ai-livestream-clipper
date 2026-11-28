import { useEffect,useState } from 'react'
import { Activity, Check, Circle, LoaderCircle, X } from 'lucide-react'
import { api,post } from '../../lib/http'
import { subscribeJob } from '../../lib/jobEvents'
import CallReconciliation from './CallReconciliation'
import HistoricalTranscript from './HistoricalTranscript'

export type Job={id:string;source_id:string;kind:string;state:string;event_seq:number;error_code:string|null;cancel_requested:boolean;result?:{candidate_reviews?:Record<string,unknown>;transcript_revision_id?:string;published_current?:boolean}}
const states:Record<string,string>={queued:'等待处理',running:'处理中',succeeded:'已完成',failed:'处理失败',partial_failed:'部分完成，需核对',cancelled:'已取消',needs_check:'结果待核对',needs_local_file:'需要本机文件'}
const kinds:Record<string,string>={transcribe:'语音转写',analyze:'讲解分析',render:'视频导出',copy:'发布文案',cover:'封面',package:'交付包',prepare_audio:'准备音频'}
export default function JobDrawer({sourceId,onClose}:{sourceId?:string;onClose:()=>void}) {
  const [expanded,setExpanded]=useState<string|null>(null)
  const [jobs,setJobs]=useState<Job[]>([]),[error,setError]=useState(''),[refresh,setRefresh]=useState(0)
  useEffect(()=>{let active=true;const controller=new AbortController();const stops:(()=>void)[]=[]
    api<{items:Job[]}>('/jobs'+(sourceId?'?source_id='+sourceId:''),{signal:controller.signal}).then(data=>{
      if(!active)return;setJobs(data.items);setError('')
      data.items.filter(j=>['queued','running'].includes(j.state)).forEach(job=>stops.push(subscribeJob(job.id,e=>{
        if(active){setError('');setJobs(old=>old.map(j=>j.id===job.id?{...j,state:e.data.state,event_seq:e.seq}:j));if(!['queued','running'].includes(e.data.state))setRefresh(n=>n+1)}
      },()=>{if(active)setError('连接暂时中断，正在重连。已提交的任务仍保存在工作区。')},job.event_seq)))
    }).catch(e=>{if(active)setError(e.message)})
    return()=>{active=false;controller.abort();stops.forEach(stop=>stop())}
  },[sourceId,refresh])
  async function resume(job:Job){try{await post('/jobs/'+job.id+'/resume',{});setRefresh(n=>n+1)}catch(e){setError((e as Error).message)}}
  async function cancel(job:Job){try{const updated=await post<Job>(`/jobs/${job.id}/cancel`,{});setJobs(old=>old.map(j=>j.id===job.id?updated:j))}catch(e){setError((e as Error).message)}}
  return <aside className="job-drawer" aria-label="处理任务"><header><Activity size={15}/><h2>处理任务</h2><button className="icon-button" aria-label="关闭任务" onClick={onClose}><X size={15}/></button></header>
    {error&&<div className="job-notice"><p role="alert">{error}</p><button className="text-button" onClick={()=>setRefresh(n=>n+1)}>重新连接</button></div>}
    {jobs.length?jobs.map(job=><div className="job-row" key={job.id}>{job.state==='succeeded'?<Check size={14}/>:job.state==='running'?<LoaderCircle size={14} className="spinning"/>:<Circle size={13}/>}<div><strong>{kinds[job.kind]||job.kind}</strong><p>{job.cancel_requested&&job.state==='running'?'将在当前调用结束后停止':job.state==='failed'&&job.result?.candidate_reviews?'自动建议未通过，候选已人工复核':job.result?.published_current===false?'识别已保存为历史稿':states[job.state]||job.state}</p>{job.state==='needs_check'&&<small>已停止自动重发，请核对调用记录与预留额度。</small>}</div>{job.state==='failed'&&job.error_code!=='provider_reconciled'&&!job.result?.candidate_reviews&&<button className="text-button" onClick={()=>resume(job)}>恢复已保存检查点</button>}{(job.state==='needs_check'||(job.state==='partial_failed'&&job.error_code==='provider_result_unknown'))&&<button className="text-button" onClick={()=>setExpanded(expanded===job.id?null:job.id)}>核对未知调用</button>}{job.result?.published_current===false&&job.result.transcript_revision_id&&<button className="text-button" onClick={()=>setExpanded(expanded===job.id?null:job.id)}>查看历史转写</button>}{expanded===job.id&&<div className="job-expanded">{(job.state==='needs_check'||job.state==='partial_failed')?<CallReconciliation jobId={job.id} onSaved={()=>{setExpanded(null);setRefresh(n=>n+1)}}/>:job.result?.transcript_revision_id&&<HistoricalTranscript sourceId={job.source_id} revisionId={job.result.transcript_revision_id}/>}</div>}{['queued','running'].includes(job.state)&&!job.cancel_requested&&<button className="text-button" onClick={()=>cancel(job)}>取消</button>}</div>):<div className="drawer-empty">暂时没有处理任务</div>}
  </aside>
}
