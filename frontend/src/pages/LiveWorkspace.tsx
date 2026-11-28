import { useCallback,useEffect,useRef,useState } from 'react'
import { FileAudio,LoaderCircle,ScanText,X } from 'lucide-react'
import { api,ApiError,post } from '../lib/http'
import { subscribeJob } from '../lib/jobEvents'
import type { Source } from '../features/sources/api'
import SourcePlayer from '../features/sources/SourcePlayer'
import TranscriptPanel from '../features/transcripts/TranscriptPanel'
import ProductSegments from '../features/products/ProductSegments'
import CandidateList from '../features/analysis/CandidateList'
import { clock } from '../features/transcripts/types'
import type { AnalysisRun,Product,Proposal,Transcript } from '../features/transcripts/types'
import type { Job } from '../features/jobs/JobDrawer'
import {useClipWorkspace} from '../features/clips/useClipWorkspace'

type Quote={id:string;requests:number;bulk_required?:boolean;bulk_enabled?:boolean;reserved_credits:string;expires_at:string;command:{kind:string}}
const terminal=new Set(['succeeded','failed','cancelled','partial_failed','needs_check','needs_local_file'])
function restored(id:string){try{return JSON.parse(sessionStorage.getItem('workspace:'+id)||'null') as {revision:string;ids:string[];ms:number}|null}catch{return null}}
export default function LiveWorkspace({source,onSourceChanged,clipId,onClipChange}:{source:Source;onSourceChanged:(s:Source)=>void;clipId?:string;onClipChange?:(id?:string)=>void}){
  const remembered=useRef(restored(source.id))
  const [doc,setDoc]=useState<Transcript|null>(null),[products,setProducts]=useState<Product[]>([]),[run,setRun]=useState<AnalysisRun|null>(null),[proposals,setProposals]=useState<Proposal[]>([])
  const [loading,setLoading]=useState(true),[error,setError]=useState(''),[refresh,setRefresh]=useState(0),[activeMs,setActiveMs]=useState(0),[selection,setSelection]=useState<string[]>(()=>remembered.current?.ids||[]),[focusId,setFocusId]=useState<string>()
  const [seek,setSeek]=useState<{ms:number;serial:number;play?:boolean}>(),[quote,setQuote]=useState<Quote|null>(null),[working,setWorking]=useState(false),[confirmError,setConfirmError]=useState(''),[jobs,setJobs]=useState<Job[]>([])
  const clips=useClipWorkspace(source,doc,selection,(ms,play)=>setSeek(old=>({ms,serial:(old?.serial||0)+1,play})),clipId,onClipChange)
  const reload=useCallback(()=>setRefresh(n=>n+1),[])
  useEffect(()=>{const controller=new AbortController();let live=true;const stops:(()=>void)[]=[]
    setLoading(true)
    Promise.allSettled([
      api<Transcript>(`/sources/${source.id}/transcript`,{signal:controller.signal}),
      api<{items:Product[]}>(`/sources/${source.id}/products`,{signal:controller.signal}),
      api<{items:AnalysisRun[]}>(`/sources/${source.id}/analysis`,{signal:controller.signal}),
      api<{items:Job[]}>(`/jobs?source_id=${source.id}`,{signal:controller.signal})
    ]).then(async values=>{
      if(!live)return
      const [transcript,catalog,analyses,tasks]=values
      const errors:string[]=[]
      if(transcript.status==='fulfilled')setDoc(transcript.value)
      else if(transcript.reason instanceof ApiError&&transcript.reason.status===404)setDoc(null)
      else if(!controller.signal.aborted)errors.push('台词暂时无法加载')
      if(catalog.status==='fulfilled')setProducts(catalog.value.items);else if(!controller.signal.aborted)errors.push('商品暂时无法加载')
      if(analyses.status==='fulfilled'){
        const latest=analyses.value.items[0]||null;setRun(latest);setProposals([])
        if(latest){
          const detail=await Promise.allSettled([api<AnalysisRun>(`/analysis-runs/${latest.id}`,{signal:controller.signal}),api<{items:Proposal[]}>(`/analysis-runs/${latest.id}/proposals`,{signal:controller.signal})])
          if(live){if(detail[0].status==='fulfilled')setRun(detail[0].value);if(detail[1].status==='fulfilled')setProposals(detail[1].value.items);else if(!controller.signal.aborted)errors.push('复核建议暂时无法加载')}
        }
      }else if(!controller.signal.aborted)errors.push('候选暂时无法加载')
      if(!live)return
      if(tasks.status==='fulfilled'){
        setJobs(tasks.value.items)
        tasks.value.items.filter(job=>!terminal.has(job.state)).forEach(job=>stops.push(subscribeJob(job.id,event=>{
          if(!live)return
          setJobs(old=>old.map(j=>j.id===job.id?{...j,state:event.data.state,event_seq:event.seq}:j))
          if(terminal.has(event.data.state))reload()
        })))
      }else if(!controller.signal.aborted)errors.push('任务状态暂时无法加载')
      if(live){setError(errors.join('；'));setLoading(false)}
    })
    return()=>{live=false;controller.abort();stops.forEach(stop=>stop())}
  },[source.id,refresh,reload])
  useEffect(()=>{if(!doc)return;if(remembered.current?.revision!==doc.id)setSelection([]);else setSelection(ids=>ids.filter(id=>doc.segments.some(s=>s.id===id)));remembered.current={revision:doc.id,ids:[],ms:0}},[doc?.id])
  useEffect(()=>{if(doc)try{sessionStorage.setItem('workspace:'+source.id,JSON.stringify({revision:doc.id,ids:selection,ms:activeMs}))}catch{}},[source.id,doc?.id,selection,activeMs])
  function locate(ms:number,ids?:string[]){setSeek(old=>({ms,serial:(old?.serial||0)+1}));if(ids?.length){setFocusId(ids[0]);setSelection(ids)}}
  async function preview(kind:'transcribe'|'analyze'){
    setWorking(true);setError('');setConfirmError('')
    try{setQuote(await post<Quote>(`/sources/${source.id}/${kind==='transcribe'?'transcript':'analysis'}/quote`,{}))}
    catch(e){setError((e as Error).message)}finally{setWorking(false)}
  }
  async function execute(){if(!quote||working)return;setWorking(true);setConfirmError('')
    try{await post<Job>('/jobs',{quote_id:quote.id},{headers:{'Idempotency-Key':'workspace:'+quote.id}});setQuote(null);reload()}
    catch(e){setConfirmError((e as Error).message)}finally{setWorking(false)}
  }
  async function review(body:Parameters<typeof post>[1]){if(!run)return;await post(`/analysis-runs/${run.id}/review`,body);reload()}
  const running=jobs.find(j=>!terminal.has(j.state))
  return <div className="live-workspace"><header className="live-header"><div><span className="eyebrow">直播工作区</span><h1>{source.name}</h1><p>{source.mode==='local'?'本机录像':'私有原片'}<span>·</span>{clock(source.duration_ms||0).replace(/\.000$/,'')}<span>·</span>{source.metadata.audio_verified?'音频已校验':'音频待准备'}</p></div><div className="live-header-actions">{running&&<span className="processing-label"><LoaderCircle size={12} className="spinning"/>处理中</span>}<button className="button" disabled={working||!!running||!source.metadata.audio_verified} onClick={()=>preview('transcribe')}><FileAudio size={13}/>{doc?'检查转写任务':'转写音频'}</button><button className="button primary" disabled={working||!!running||!doc} onClick={()=>preview('analyze')}><ScanText size={13}/>分析片段</button></div></header>
    {error&&<div className="workspace-notice"><span role="alert">{error}</span><button className="text-button" onClick={reload}>重新加载</button></div>}
    <div className="live-layout"><TranscriptPanel sourceId={source.id} document={doc} activeMs={activeMs} selectedIds={selection} onSelection={setSelection} onSeek={locate} onSaved={value=>{setDoc(value);reload()}} durationMs={source.duration_ms||0} focusId={focusId}/>
      <main className="live-main"><div className="player-region"><div className="player-context"><span>原片预览</span><span>{clock(activeMs)}</span></div><SourcePlayer source={source} onChanged={onSourceChanged} seekRequest={seek} onTime={setActiveMs}/><div className="selection-context">{selection.length?`已选择 ${selection.length} 句台词`:'点击左侧原话定位，勾选台词后关联商品。'}{selection.length>0&&<button className="text-button" onClick={()=>setSelection([])}>清除选择</button>}</div></div><div className="product-region"><ProductSegments sourceId={source.id} products={products} selectedIds={selection} currentRevisionId={doc?.id||null} onChanged={reload}/>{clips.panel}</div></main>
      <CandidateList run={run} currentRevisionId={doc?.id||null} proposals={proposals} onSeek={locate} onReview={review} onCreate={candidate=>clips.create(candidate.segment_ids,candidate.title,run?.transcript_revision_id)}/></div>{clips.editor}
    {loading&&!doc&&<span className="workspace-loading" role="status">正在读取工作区…</span>}
    {quote&&<div className="modal-backdrop"><section className="import-modal quote-modal" role="dialog" aria-modal="true" aria-labelledby="quote-title"><header className="modal-heading"><h2 id="quote-title">检查{quote.command.kind==='transcribe'?'转写':'分析'}任务</h2><button className="icon-button" aria-label="关闭任务检查" disabled={working} onClick={()=>setQuote(null)}><X size={15}/></button></header><div className="quote-content"><dl><div><dt>新增模型请求</dt><dd>{quote.requests} 次</dd></div><div><dt>内部预留额度</dt><dd>{quote.reserved_credits}</dd></div></dl><p>{quote.requests?'确认后才会提交模型请求。':'将复用已经保存的响应，不新增模型调用。'}</p><p className="field-note">小样范围：原片不超过90秒，且本任务不超过2次新增请求；超过范围需开启批量云调用。</p>{quote.bulk_required&&!quote.bulk_enabled&&<p className="error-message" role="alert">批量云调用未开启，不能提交此任务。</p>}<small>内部额度不是供应商实际费用，具体扣费以控制台为准。</small>{confirmError&&<p className="error-message" role="alert">{confirmError}</p>}<div className="modal-actions"><button className="button" disabled={working} onClick={()=>setQuote(null)}>取消</button><button className="button primary" disabled={working||!!(quote.bulk_required&&!quote.bulk_enabled)} onClick={execute}>{working?'正在提交…':'确认并开始'}</button></div></div></section></div>}
  </div>
}
