import { useState } from 'react'
import { X } from 'lucide-react'
import { api } from '../../lib/http'
import type { Segment,Transcript } from './types'

export default function TranscriptEditor({sourceId,document,segment,durationMs,onSaved,onClose}:{sourceId:string;document:Transcript|null;segment?:Segment;durationMs:number;onSaved:(t:Transcript)=>void;onClose:()=>void}){
  const [text,setText]=useState(segment?.text||''),[start,setStart]=useState(String((segment?.start_ms||0)/1000)),[end,setEnd]=useState(String((segment?.end_ms||Math.min(durationMs,3000))/1000))
  const [busy,setBusy]=useState(false),[error,setError]=useState('')
  async function save(e:React.FormEvent){
    e.preventDefault();setError('')
    const a=Math.round(Number(start)*1000),b=Math.round(Number(end)*1000)
    if(!Number.isFinite(a)||!Number.isFinite(b)||a<0||b<=a||b>durationMs||!text.trim()){setError('请检查原话和时间区间');return}
    const changed={id:segment?.id||crypto.randomUUID(),start_ms:a,end_ms:b,text:text.trim()}
    const rows=document?document.segments.map(s=>s.id===segment?.id?changed:{id:s.id,start_ms:s.start_ms,end_ms:s.end_ms,text:s.text}):[]
    if(!segment)rows.push(changed)
    setBusy(true)
    try{const result=await api<Transcript>(`/sources/${sourceId}/transcript`,{method:'PUT',body:JSON.stringify({expected_revision_id:document?.id||null,segments:rows})});onSaved(result);onClose()}
    catch(e){setError((e as Error).message)}finally{setBusy(false)}
  }
  return <div className="modal-backdrop"><section className="import-modal" role="dialog" aria-modal="true" aria-labelledby="transcript-edit-title"><header className="modal-heading"><h2 id="transcript-edit-title">{segment?'校对这句台词':'录入台词'}</h2><button className="icon-button" aria-label="关闭校对" disabled={busy} onClick={onClose}><X size={15}/></button></header><form onSubmit={save}><label>原话<textarea autoFocus aria-label="台词内容" value={text} rows={5} maxLength={8000} required onChange={e=>setText(e.target.value)}/></label><div className="time-fields"><label>开始（秒）<input type="number" step="0.001" min="0" required value={start} onChange={e=>setStart(e.target.value)}/></label><label>结束（秒）<input type="number" step="0.001" min="0" required value={end} onChange={e=>setEnd(e.target.value)}/></label></div><p className="field-note">保存为新版本。原始转写会保留，未修改的台词保留原有时间依据。</p>{error&&<p className="error-message" role="alert">{error}</p>}<div className="modal-actions"><button type="button" className="button" disabled={busy} onClick={onClose}>取消</button><button className="button primary" disabled={busy}>{busy?'正在保存…':'保存校对'}</button></div></form></section></div>
}
