import {useEffect,useMemo,useState} from 'react'
import ConfirmDialog from '../../components/ConfirmDialog'
import {History,X} from 'lucide-react'
import {api,post} from '../../lib/http'
import type {Clip,ClipDocument} from './types'
import RangeControls from './RangeControls'
import CueEditor from './CueEditor'
import CropControls from './CropControls'
import RenderPanel from '../renders/RenderPanel'
import LocalExportDialog from '../exports/LocalExportDialog'
import type {Source} from '../sources/api'
import CopyPanel from './CopyPanel'
import CoverPicker from './CoverPicker'
import ClipProduct from './ClipProduct'
import ExportReview from '../exports/ExportReview'
import {canonicalJson} from '../../lib/canonicalJson'
type Revision={revision_id:string;number:number;document:ClipDocument}
export default function ClipEditor({clip,source,sourceDurationMs,sourceMode='local',onSaved,onClose,onSeek}:{clip:Clip;source?:Source;sourceDurationMs:number;sourceMode?:'local'|'uploaded';onSaved:(clip:Clip)=>void;onClose:()=>void;onSeek:(ms:number,play?:boolean)=>void}){
  const [doc,setDoc]=useState<ClipDocument>(()=>structuredClone(clip.document)),[busy,setBusy]=useState(false),[error,setError]=useState(''),[history,setHistory]=useState<Revision[]|null>(null),[compare,setCompare]=useState<Revision|null>(null)
  const dirty=useMemo(()=>canonicalJson(doc)!==canonicalJson(clip.document),[doc,clip.document])
  const [exporting,setExporting]=useState(false),[confirmClose,setConfirmClose]=useState(false)
  function requestClose(){if(dirty)setConfirmClose(true);else onClose()}
  useEffect(()=>{if(!dirty)return;const prevent=(event:BeforeUnloadEvent)=>{event.preventDefault();event.returnValue=''};window.addEventListener('beforeunload',prevent);return()=>window.removeEventListener('beforeunload',prevent)},[dirty])
  async function save(e:React.FormEvent){e.preventDefault();setBusy(true);setError('')
    try{const result=await api<Clip>(`/clips/${clip.id}`,{method:'PUT',body:JSON.stringify({expected_revision_id:clip.revision_id,document:doc})});onSaved(result)}catch(e){setError((e as Error).message)}finally{setBusy(false)}
  }
  async function revisions(){try{setHistory((await api<{items:Revision[]}>(`/clips/${clip.id}/revisions`)).items)}catch(e){setError((e as Error).message)}}
  async function adopt(){if(!compare)return;setBusy(true);try{onSaved(await post<Clip>(`/clips/${clip.id}/revisions/${compare.revision_id}/adopt`,{expected_revision_id:clip.revision_id}));setCompare(null);setHistory(null)}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
  return <aside className="clip-editor" role="dialog" aria-label="编辑切片" onKeyDown={e=>{if(e.key==='Escape'&&!busy&&!(e.target as HTMLElement).closest('[aria-modal="true"]')){e.stopPropagation();requestClose()}}}><header className="editor-heading"><div><span className="eyebrow">切片编辑 · v{clip.number}</span><h2>{clip.document.title}</h2></div><button className="icon-button" aria-label="关闭切片编辑" disabled={busy} onClick={requestClose}><X size={16}/></button></header><form onSubmit={save}><div className="editor-body"><label>切片标题<input value={doc.title} onChange={e=>setDoc({...doc,title:e.target.value})} required maxLength={200}/></label><ClipProduct document={doc} onChange={setDoc}/><RangeControls document={doc} durationMs={sourceDurationMs} onChange={setDoc} onSeek={onSeek}/><CropControls document={doc} onChange={setDoc}/><CueEditor cues={doc.cues} startMs={doc.range.start_ms} endMs={doc.range.end_ms} onChange={cues=>setDoc({...doc,cues})} onSeek={onSeek}/><fieldset className="editor-section"><legend>封面与文案</legend><label>封面取帧时间（秒）<input type="number" min={doc.range.start_ms/1000} max={(doc.range.end_ms-1)/1000} step=".001" value={doc.cover_ms/1000} onChange={e=>setDoc({...doc,cover_ms:Math.round(Number(e.target.value)*1000)})}/></label><label>封面文字<input value={doc.cover_text} maxLength={80} onChange={e=>setDoc({...doc,cover_text:e.target.value})}/></label><label>发布文案<textarea rows={4} value={doc.copy} maxLength={8000} onChange={e=>setDoc({...doc,copy:e.target.value})}/></label>{source&&<CoverPicker clip={clip} source={source} document={doc} dirty={dirty} onSeek={onSeek}/>}</fieldset><CopyPanel clip={clip} dirty={dirty} onAdopted={onSaved}/>{source&&<div className="local-export-launch"><button className="button" type="button" disabled={dirty} onClick={()=>setExporting(true)}>本机导出</button></div>}<RenderPanel clip={clip} sourceMode={sourceMode} onRendered={onSaved} disabled={dirty}/>{source&&<ExportReview clip={clip} dirty={dirty} onChanged={onSaved}/>}<button className="button" type="button" onClick={revisions}><History size={12}/>查看历史版本</button>{history&&<div className="revision-list">{history.map(r=><button type="button" key={r.revision_id} onClick={()=>setCompare(r)}>v{r.number} · {r.document.title} · {r.document.range.start_ms/1000}–{r.document.range.end_ms/1000}s</button>)}</div>}{compare&&<div className="revision-compare"><p>历史 v{compare.number} / 当前 v{clip.number}</p><p>范围：{compare.document.range.start_ms/1000}–{compare.document.range.end_ms/1000}s / {doc.range.start_ms/1000}–{doc.range.end_ms/1000}s</p><p>比例：{compare.document.ratio} / {doc.ratio}；字幕：{compare.document.cues.length} / {doc.cues.length}</p><button type="button" className="button" disabled={busy} onClick={adopt}>采用此版本为新稿</button></div>}</div><footer className="editor-footer">{error&&<p className="error-message" role="alert">{error}</p>}<p>{dirty?'有未保存修改':'当前版本已保存'} · 修改后需重新渲染与确认</p><button className="button primary" disabled={busy||!dirty}>{busy?'正在保存…':'保存新版本'}</button></footer></form>{confirmClose&&<ConfirmDialog onCancel={()=>setConfirmClose(false)} onConfirm={onClose}/>}{exporting&&source&&<LocalExportDialog clips={[clip]} source={source} onClose={()=>setExporting(false)}/>}</aside>
}
