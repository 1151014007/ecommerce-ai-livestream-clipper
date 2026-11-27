import { useEffect,useMemo,useRef,useState } from 'react'
import { Check,ChevronLeft,ChevronRight,Pencil,Plus } from 'lucide-react'
import { api } from '../../lib/http'
import type { Segment,Transcript } from './types'
import { clock,timingLabels } from './types'
import TranscriptEditor from './TranscriptEditor'
import TranscriptSearch from './TranscriptSearch'

export default function TranscriptPanel({sourceId,document,activeMs,selectedIds,onSelection,onSeek,onSaved,durationMs=0,focusId}:{sourceId:string;document:Transcript|null;activeMs:number;selectedIds:string[];onSelection:(ids:string[])=>void;onSeek:(ms:number)=>void;onSaved:(t:Transcript)=>void;durationMs?:number;focusId?:string}){
  const [q,setQ]=useState(''),[matches,setMatches]=useState<{key:string;items:Segment[]}|null>(null),[error,setError]=useState(''),[page,setPage]=useState(0),[editing,setEditing]=useState<Segment|null|undefined>(undefined)
  const container=useRef<HTMLDivElement>(null)
  const searchKey=sourceId+':'+document?.id+':'+q.trim()
  useEffect(()=>{const controller=new AbortController();setPage(0)
    if(!q.trim()||!document){setMatches(null);return()=>controller.abort()}
    const timer=setTimeout(()=>api<{items:Segment[]}>(`/sources/${sourceId}/transcript/search?q=${encodeURIComponent(q.trim())}`,{signal:controller.signal}).then(r=>{if(!controller.signal.aborted){setMatches({key:searchKey,items:r.items});setError('')}}).catch(e=>{if(!controller.signal.aborted)setError(e.message)}),180)
    return()=>{clearTimeout(timer);controller.abort()}
  },[q,sourceId,document?.id])
  const searching=!!q.trim()&&!!document&&matches?.key!==searchKey
  const rows=useMemo(()=>q.trim()?(matches?.key===searchKey?matches.items:[]):document?.segments??[],[matches,document,q,searchKey])
  useEffect(()=>{if(!focusId)return;const index=rows.findIndex(s=>s.id===focusId);if(index>=0)setPage(Math.floor(index/100))},[focusId,rows])
  useEffect(()=>{if(focusId){const item=container.current?.querySelector(`[data-segment-id="${CSS.escape(focusId)}"]`);item?.scrollIntoView({block:'nearest'})}},[focusId,page])
  const visible=rows.slice(page*100,(page+1)*100)
  return <section className="transcript-panel"><header className="panel-heading"><h2>台词</h2><span>{document?`v${document.number} · ${document.segments.length} 句`:'未转写'}</span>{durationMs>0&&<button className="icon-button" title="录入台词" onClick={()=>setEditing(null)}><Plus size={14}/></button>}</header><TranscriptSearch value={q} onChange={setQ}/>
    {error&&<p className="error-message panel-error" role="alert">{error}</p>}
    <div className="transcript-rows" ref={container}>{!document?<div className="panel-empty"><h3>还没有转写</h3><p>准备音频后可转写，也可以手工录入原话。</p></div>:!rows.length?<div className="panel-empty">{searching?'正在搜索台词…':q?'没有找到匹配的台词':'此版本没有识别到语音'}</div>:visible.map((segment,index)=><article key={segment.id} data-segment-id={segment.id} className={'transcript-row '+(activeMs>=segment.start_ms&&activeMs<segment.end_ms?'playing ':'')+(selectedIds.includes(segment.id)?'selected':'')}><div className="transcript-row-meta"><label className="sentence-selection"><input aria-label={`选择台词 ${page*100+index+1}`} type="checkbox" checked={selectedIds.includes(segment.id)} onChange={e=>onSelection(e.target.checked?[...selectedIds,segment.id]:selectedIds.filter(id=>id!==segment.id))}/><Check size={9}/></label><button className="text-button timestamp" onClick={()=>onSeek(segment.start_ms)}>{clock(segment.start_ms)}</button><span className={'timing-label '+segment.timing_source}>{timingLabels[segment.timing_source]||'待核对时间'}</span><button className="icon-button edit-sentence" aria-label={`校对台词 ${page*100+index+1}`} onClick={()=>setEditing(segment)}><Pencil size={11}/></button></div><button className="transcript-text" aria-label={'定位台词 '+segment.text} onClick={()=>onSeek(segment.start_ms)}>{segment.text}</button></article>)}</div>
    {rows.length>100&&<footer className="transcript-pager"><button className="icon-button" aria-label="上一页台词" disabled={!page} onClick={()=>setPage(n=>n-1)}><ChevronLeft size={13}/></button><span>{page*100+1}–{Math.min((page+1)*100,rows.length)} / {rows.length}</span><button className="icon-button" aria-label="下一页台词" disabled={(page+1)*100>=rows.length} onClick={()=>setPage(n=>n+1)}><ChevronRight size={13}/></button></footer>}
    {editing!==undefined&&<TranscriptEditor sourceId={sourceId} document={document} segment={editing||undefined} durationMs={durationMs||Math.max(0,...(document?.segments.map(s=>s.end_ms)||[]))} onSaved={onSaved} onClose={()=>setEditing(undefined)}/>}
  </section>
}
