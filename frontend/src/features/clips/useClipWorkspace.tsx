import {useEffect,useState} from 'react'
import {FileVideo,Plus} from 'lucide-react'
import {api,post} from '../../lib/http'
import type {Source} from '../sources/api'
import type {Transcript} from '../transcripts/types'
import type {Clip,ClipDocument} from './types'
import ClipEditor from './ClipEditor'
export function useClipWorkspace(source:Source,transcript:Transcript|null,selection:string[],onSeek:(ms:number,play?:boolean)=>void){
  const [clips,setClips]=useState<Clip[]>([]),[editing,setEditing]=useState<Clip|null>(null),[error,setError]=useState(''),[busy,setBusy]=useState(false),[refresh,setRefresh]=useState(0)
  useEffect(()=>{const c=new AbortController();api<{items:Clip[]}>(`/clips?source_id=${source.id}`,{signal:c.signal}).then(r=>setClips(r.items)).catch(e=>{if(!c.signal.aborted)setError(e.message)});return()=>c.abort()},[source.id,refresh])
  async function create(ids=selection,title?:string,revisionId=transcript?.id){if(!revisionId||!ids.length)return;setBusy(true);setError('')
    try{const document=await post<ClipDocument>(`/sources/${source.id}/clips/draft`,{transcript_revision_id:revisionId,segment_ids:ids,title});const clip=await post<Clip>(`/sources/${source.id}/clips`,{document});setEditing(clip);setRefresh(n=>n+1)}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
  return {create,editing,panel:<section className="source-clips"><header className="panel-heading"><h2>已保存切片</h2><span>{clips.length} 条</span><button className="button" disabled={busy||!selection.length} onClick={()=>create()}><Plus size={12}/>从所选台词创建</button></header>{error&&<p className="error-message panel-error" role="alert">{error}</p>}{clips.length?<div className="source-clip-rows">{clips.map(c=><button key={c.id} onClick={()=>setEditing(c)}><FileVideo size={13}/><span>{c.document.title}</span><small>v{c.number} · {c.document.ratio==='original'?'原比例':c.document.ratio} · {((c.document.range.end_ms-c.document.range.start_ms)/1000).toFixed(1)}s</small></button>)}</div>:<p className="clip-list-note">勾选台词或采用候选，保存为可编辑切片。</p>}</section>,editor:editing?<ClipEditor key={editing.revision_id} clip={editing} sourceDurationMs={source.duration_ms||0} sourceMode={source.mode} source={source} onSeek={onSeek} onClose={()=>setEditing(null)} onSaved={value=>{setEditing(value);setRefresh(n=>n+1)}}/>:null}
}
