import {useEffect,useRef,useState} from 'react'
import {Archive,Check,FileUp,RefreshCw,ShieldCheck} from 'lucide-react'
import {api,post} from '../../lib/http'
import {computeJob} from '../../lib/computeJob'
import type {Clip} from '../clips/types'
import type {Source} from '../sources/api'
type Approval={id:string;clip_id:string;clip_revision_id:string;artifact_id:string;title:string;number:number;current:boolean}
type Receipt={id:string;clip_revision_id:string;verification:string;stale:boolean;encoding:string}
type Inspection={clip:Clip;source:Source;artifact:{id:string;verification:string;source_verification?:string;encoding?:string;media:{width:number;height:number;duration_ms:number};files:Record<string,{sha256:string;size_bytes:number}>}|null;blocking:{code:string;message:string}[];review_digest:string|null}
type RightsDraft={expected:number;rights:Source['rights']}
export default function ExportReview({clip,dirty,onChanged}:{clip:Clip;dirty:boolean;onChanged:(c:Clip)=>void}){
  const [info,setInfo]=useState<Inspection|null>(null),[receipts,setReceipts]=useState<Receipt[]>([]),[approvals,setApprovals]=useState<Approval[]>([]),[selected,setSelected]=useState<string[]>([])
  const [content,setContent]=useState(false),[rights,setRights]=useState(false),[clientSource,setClientSource]=useState(false),[approximate,setApproximate]=useState(false)
  const [busy,setBusy]=useState(false),[note,setNote]=useState(''),[error,setError]=useState(''),[refresh,setRefresh]=useState(0),[rightsDraft,setRightsDraft]=useState<RightsDraft|null>(null)
  const [bundle,setBundle]=useState<{id:string;sha256:string;size_bytes:number;state:string}|null>(null)
  const controller=useRef<AbortController|null>(null)
  function reload(){setRefresh(n=>n+1)}
  useEffect(()=>{controller.current?.abort();const c=new AbortController();controller.current=c;setBusy(true)
    Promise.allSettled([api<Inspection>('/clips/'+clip.id+'/export-review',{signal:c.signal}),api<{items:Receipt[]}>('/clips/'+clip.id+'/local-receipts',{signal:c.signal}),api<{items:Approval[]}>('/approvals?source_id='+clip.document.source_id,{signal:c.signal})]).then(values=>{
      if(c.signal.aborted)return
      const [inspection,reports,confirmed]=values
      if(inspection.status==='fulfilled'){setContent(false);setRights(false);setClientSource(false);setApproximate(false);setBundle(null);setInfo(inspection.value);setError('')}else setError(inspection.reason.message)
      if(reports.status==='fulfilled')setReceipts(reports.value.items)
      if(confirmed.status==='fulfilled'){
        const seen=new Set<string>(),items=confirmed.value.items.filter(a=>{if(!a.current||seen.has(a.clip_id))return false;seen.add(a.clip_id);return true})
        setApprovals(items);setSelected(old=>old.filter(id=>items.some(a=>a.id===id)))
      }
      setBusy(false)
    });return()=>{c.abort();controller.current?.abort()}
  },[clip.id,clip.revision_id,clip.active_render_id,refresh])
  useEffect(()=>{setContent(false);setRights(false);setClientSource(false);setApproximate(false);setBundle(null)},[dirty])
  function run(){controller.current?.abort();const c=new AbortController();controller.current=c;setBusy(true);setError('');return c}
  async function saveRights(){if(!info||!rightsDraft)return;const c=run()
    try{await api('/sources/'+info.source.id+'/rights',{method:'PATCH',body:JSON.stringify({expected_rights_version:rightsDraft.expected,rights:rightsDraft.rights}),signal:c.signal});if(!c.signal.aborted){setRightsDraft(null);reload()}}
    catch(e){if(!c.signal.aborted)setError((e as Error).message)}finally{if(controller.current===c)setBusy(false)}
  }
  async function approve(){if(!info?.artifact||!info.review_digest)return;const c=run()
    try{const value=await post<Approval>('/clips/'+clip.id+'/approve',{review_digest:info.review_digest,expected_revision_id:clip.revision_id,artifact_id:info.artifact.id,reviewed_content:content,reviewed_rights:rights,acknowledge_client_source:clientSource,acknowledge_approximate:approximate},{signal:c.signal})
      if(c.signal.aborted)return;setSelected(old=>[...new Set([...old,value.id])]);setNote('当前版本已确认');reload()}
    catch(e){if(!c.signal.aborted)setError((e as Error).message)}finally{if(controller.current===c)setBusy(false)}
  }
  async function upload(receipt:Receipt,file:File){if(file.size>64*1024**2){setError('成片不能超过64 MiB');return}const c=run();setNote('正在上传本机成片…')
    try{await api('/local-receipts/'+receipt.id+'/video',{method:'PUT',body:file,signal:c.signal,headers:{'Content-Type':'video/mp4'}})
      const job=await computeJob('/local-receipts/'+receipt.id+'/verify/quote',{},c.signal,value=>setNote(value.state==='queued'?'等待解码核验':'正在独立解码并核对哈希…'))
      if(!job.result.artifact_id)throw new Error('未取得成片核验记录')
      const current=await api<Clip>('/clips/'+clip.id,{signal:c.signal});if(c.signal.aborted)return;setNote('成片已独立解码，原浏览器回执仍保留原级别');onChanged(current);reload()
    }catch(e){if(!c.signal.aborted)setError((e as Error).message)}finally{if(controller.current===c)setBusy(false)}
  }
  async function generate(){const c=run();setNote('检查已确认片段…');setBundle(null)
    try{const job=await computeJob('/exports/quote',{approval_ids:selected},c.signal,value=>setNote(value.state==='queued'?'等待打包':'正在写入并校验交付包…'),{stablePrefix:'package:',allowPartial:true})
      const result=await api<{id:string;sha256:string;size_bytes:number;state:string}>('/exports/'+job.result.export_id,{signal:c.signal});if(c.signal.aborted)return;setBundle(result);setNote(result.state==='partial_failed'?'部分片段未完成，已完成内容可下载，详情见清单':'内容包已完成哈希核验')}
    catch(e){if(!c.signal.aborted)setError((e as Error).message)}finally{if(controller.current===c)setBusy(false)}
  }
  const currentApproval=approvals.find(a=>a.clip_id===clip.id&&a.clip_revision_id===clip.revision_id)
  const client=info?.artifact?.source_verification==='client_reported',fast=info?.artifact?.encoding==='fast_copy'
  return <fieldset className="editor-section export-review"><legend>审核与交付 <small>确认具体版本，保留来源和每个文件的校验值</small></legend>
    <div className="review-heading"><span>{currentApproval?'此版本已确认':'此版本待确认'}</span><button type="button" className="icon-button" aria-label="刷新审核信息" disabled={busy} onClick={reload}><RefreshCw size={12}/></button></div>
    {info&&<><div className="review-verification"><ShieldCheck size={13}/><div><strong>{info.artifact?'服务器已解码核验':'尚无服务器核验的成片'}</strong>{info.artifact&&<small>{info.artifact.media.width}×{info.artifact.media.height} · {(info.artifact.media.duration_ms/1000).toFixed(2)}s</small>}</div></div>
      {info.source.rights.author&&<p className="field-note">来源作者：{info.source.rights.author}</p>}{info.source.rights.license&&<p className="field-note">许可：{info.source.rights.license}</p>}{info.source.rights.note&&<p className="field-note">{info.source.rights.note}</p>}
      <button className="text-button rights-toggle" type="button" disabled={busy} onClick={()=>setRightsDraft({expected:info.source.rights_version||0,rights:{...info.source.rights}})}>核对或修改使用权资料</button>
      {rightsDraft&&<div className="rights-edit"><label>使用权状态<select value={rightsDraft.rights.status} onChange={e=>setRightsDraft({...rightsDraft,rights:{...rightsDraft.rights,status:e.target.value}})}><option value="review_needed">待核对</option><option value="self_owned">自有素材</option><option value="license_checked">已核对使用许可</option></select></label>{rightsDraft.rights.status==='license_checked'&&<><label>作者<input value={rightsDraft.rights.author||''} onChange={e=>setRightsDraft({...rightsDraft,rights:{...rightsDraft.rights,author:e.target.value}})}/></label><label>公开来源地址<input type="url" value={rightsDraft.rights.source_url||''} onChange={e=>setRightsDraft({...rightsDraft,rights:{...rightsDraft.rights,source_url:e.target.value}})}/></label><label>许可名称<input value={rightsDraft.rights.license||''} onChange={e=>setRightsDraft({...rightsDraft,rights:{...rightsDraft.rights,license:e.target.value}})}/></label></>}<label>公开来源说明<textarea rows={2} value={rightsDraft.rights.note||''} onChange={e=>setRightsDraft({...rightsDraft,rights:{...rightsDraft.rights,note:e.target.value}})}/></label><p className="field-note">上述资料会写入交付清单。保存后需要重新确认。</p><div className="range-actions"><button className="button" type="button" disabled={busy} onClick={saveRights}>保存使用权资料</button><button className="button" type="button" disabled={busy} onClick={()=>setRightsDraft(null)}>取消</button></div></div>}
      {info.blocking.map(reason=><p className="review-blocking" key={reason.code}>{reason.message}</p>)}
      {receipts.filter(r=>!r.stale&&r.clip_revision_id===clip.revision_id).slice(0,3).map(receipt=><div className="receipt-upload" key={receipt.id}><FileUp size={13}/><div><strong>本机成片 · 浏览器回执</strong><p>上传同一 MP4 后独立核验，才能加入服务器交付包。</p><label className="button">上传 MP4 进行核验<input aria-label="上传本机成片 MP4" type="file" accept="video/mp4,.mp4" disabled={busy||dirty} onChange={e=>{const file=e.target.files?.[0];if(file)void upload(receipt,file)}}/></label></div></div>)}
      <label className="checkbox-label"><input type="checkbox" checked={content} disabled={busy||dirty} onChange={e=>setContent(e.target.checked)}/>我已检查本版本的画面、字幕、文案和商品归属</label>
      <label className="checkbox-label"><input type="checkbox" checked={rights} disabled={busy||dirty} onChange={e=>setRights(e.target.checked)}/>我已核对录像使用权及来源信息</label>
      {client&&<label className="checkbox-label"><input type="checkbox" checked={clientSource} disabled={busy||dirty} onChange={e=>setClientSource(e.target.checked)}/>我已核对本机原片与该成片的对应关系，来源指纹由浏览器报告</label>}
      {fast&&<label className="checkbox-label"><input type="checkbox" checked={approximate} disabled={busy||dirty} onChange={e=>setApproximate(e.target.checked)}/>我已试听并接受快速复制的关键帧切点偏移</label>}
      <button className="button" type="button" disabled={busy||dirty||!info.review_digest||!content||!rights||(client&&!clientSource)||(fast&&!approximate)} onClick={approve}><Check size={12}/>确认当前版本</button></>}
    {!!approvals.length&&<div className="package-selection"><h3>本场已确认片段</h3>{approvals.map(a=><label className="checkbox-label" key={a.id}><input type="checkbox" aria-label={'加入交付包 '+a.title} checked={selected.includes(a.id)} disabled={busy} onChange={e=>setSelected(old=>e.target.checked?[...old,a.id]:old.filter(id=>id!==a.id))}/><span>{a.title}<small>v{a.number}</small></span></label>)}<button className="button" type="button" disabled={busy||!selected.length||selected.length>10||dirty} onClick={generate}><Archive size={12}/>生成交付包（{selected.length}）</button></div>}
    {note&&<p className="field-note" role="status">{note}</p>}{error&&<p className="error-message" role="alert">{error}</p>}
    {bundle&&<div className="final-package"><a className="button primary" href={'/api/v1/exports/'+bundle.id+'/file'} download>下载已审核内容包</a><p>{(bundle.size_bytes/1024**2).toFixed(2)} MiB · SHA-256</p><code>{bundle.sha256}</code></div>}
    <p className="delivery-unavailable">素材中心接收接口尚未配置，可先下载内容包；不会显示为已交付。</p>
  </fieldset>
}
