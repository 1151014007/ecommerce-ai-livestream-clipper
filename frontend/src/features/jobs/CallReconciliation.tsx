import {useEffect,useState} from 'react'
import {api,post} from '../../lib/http'

type Call={step_id:string;step_key:string;request_key:string;state:string;reserved_credits:string}
function Decision({jobId,call,onSaved}:{jobId:string;call:Call;onSaved:()=>void}){
  const [decision,setDecision]=useState(''),[note,setNote]=useState(''),[confirmed,setConfirmed]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState('')
  async function save(){setBusy(true);setError('');try{await post('/jobs/'+jobId+'/calls/'+call.step_id+'/reconcile',{decision,note,confirmed});onSaved()}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
  return <fieldset className="editor-section"><legend>调用 {call.step_key}</legend><p className="field-note">请求指纹：{call.request_key} · 内部预留 {call.reserved_credits}</p>
    <label>供应商核对结论<select value={decision} onChange={e=>{setDecision(e.target.value);setConfirmed(false)}} disabled={busy}><option value="">请选择已核实的结论</option><option value="not_charged">确认未扣费或请求被拒绝</option><option value="charged_no_result">确认已扣费，结果无法取回</option></select></label>
    <label>核对依据<textarea value={note} minLength={12} maxLength={1000} rows={3} onChange={e=>{setNote(e.target.value);setConfirmed(false)}} disabled={busy}/></label>
    <label className="check-label"><input type="checkbox" checked={confirmed} disabled={busy} onChange={e=>setConfirmed(e.target.checked)}/>我已核对供应商账单和请求记录</label>
    <p className="field-note">此操作记录账单结论并结算内部预留，不会再次调用模型。新生成需要重新检查、确认；记录后不能修改结论。</p>
    {error&&<p role="alert">{error}</p>}<button className="button" disabled={busy||!decision||note.trim().length<12||!confirmed} onClick={save}>记录核对结论</button></fieldset>
}
export default function CallReconciliation({jobId,onSaved}:{jobId:string;onSaved:()=>void}){
  const [calls,setCalls]=useState<Call[]|null>(null),[error,setError]=useState('')
  useEffect(()=>{const controller=new AbortController();api<{items:Call[]}>('/jobs/'+jobId+'/calls',{signal:controller.signal}).then(r=>{if(!controller.signal.aborted)setCalls(r.items)}).catch(e=>{if(!controller.signal.aborted)setError(e.message)});return()=>controller.abort()},[jobId])
  return <div>{error&&<p role="alert">{error}</p>}{calls===null?<p>读取调用记录…</p>:!calls.some(c=>c.state==='unknown')?<p>此任务没有待核对的自有调用。请查看本场其他待核对任务。</p>:calls.filter(c=>c.state==='unknown').map(call=><Decision key={call.step_id} jobId={jobId} call={call} onSaved={onSaved}/>)}</div>
}
