import {useEffect,useRef,useState,useSyncExternalStore} from 'react'
import {Image,LocateFixed} from 'lucide-react'
import {api} from '../../lib/http'
import {computeJob} from '../../lib/computeJob'
import {currentBinding} from '../../media/fileBinding'
import {renderLocalCover} from '../../media/localRenderer'
import {mediaBusy,subscribeMedia} from '../../media/ffmpegRuntime'
import type {Clip,ClipDocument} from './types'
import type {Source} from '../sources/api'
export default function CoverPicker({clip,source,document:doc,dirty,onSeek}:{clip:Clip;source:Source;document:ClipDocument;dirty:boolean;onSeek:(ms:number)=>void}){
  const [image,setImage]=useState(''),[busy,setBusy]=useState(false),[note,setNote]=useState(''),[error,setError]=useState('')
  const control=useRef<AbortController|null>(null),objectURL=useRef(''),occupied=useSyncExternalStore(subscribeMedia,mediaBusy,()=>false)
  const recipe=JSON.stringify([clip.revision_id,doc.cover_ms,doc.cover_text,doc.ratio,doc.crop_center,dirty])
  useEffect(()=>{control.current?.abort();const c=new AbortController();control.current=c;setBusy(false);setImage('');setNote('');if(objectURL.current){URL.revokeObjectURL(objectURL.current);objectURL.current=''}
    if(!dirty)api<{items:{current:boolean;value:{artifact_id:string}}[]}>(`/clips/${clip.id}/outputs?kind=cover`,{signal:c.signal}).then(r=>{if(c.signal.aborted)return;const result=r.items.find(x=>x.current);if(result){setImage(`/api/v1/artifacts/${result.value.artifact_id}/files/cover.png`);setNote('服务器已解码的真实帧')}}).catch(e=>{if(!c.signal.aborted)setError(e.message)})
    return()=>{c.abort();if(objectURL.current){URL.revokeObjectURL(objectURL.current);objectURL.current=''}}
  },[clip.id,recipe])
  async function preview(){control.current?.abort();const c=new AbortController();control.current=c;setBusy(true);setError('');setNote('正在提取视频画面…')
    try{const binding=currentBinding(source.id)
      if(binding){const bytes=await renderLocalCover(binding,doc,{sha256:source.sha256||'',size:source.size_bytes||0},c.signal);c.signal.throwIfAborted();if(objectURL.current)URL.revokeObjectURL(objectURL.current);objectURL.current=URL.createObjectURL(new Blob([bytes as Uint8Array<ArrayBuffer>],{type:'image/png'}));setImage(objectURL.current);setNote('本机真实帧预览 · 最终导出按同一版本重新取帧')}
      else{const job=await computeJob(`/clips/${clip.id}/cover/quote`,{expected_revision_id:clip.revision_id},c.signal,j=>setNote(j.state==='queued'?'等待本地处理进程':'正在校验真实视频帧…'));c.signal.throwIfAborted();setImage(`/api/v1/artifacts/${job.result.artifact_id}/files/cover.png`);setNote('服务器已解码的真实帧')}
    }catch(e){if(!c.signal.aborted){setError((e as Error).message);setNote('')}}finally{if(control.current===c)setBusy(false)}
  }
  return <div className="cover-picker"><div className="cover-picker-actions"><button className="button" type="button" disabled={busy||dirty||occupied||(source.mode==='local'&&!currentBinding(source.id))} onClick={preview}><Image size={12}/>{busy?'正在取帧…':'预览真实帧封面'}</button><button className="button" type="button" onClick={()=>onSeek(doc.cover_ms)}><LocateFixed size={12}/>定位这一帧</button></div>{dirty&&<p className="field-note">封面配方已变化，请先保存新版本，旧封面预览已失效。</p>}{image&&<img src={image} alt="真实视频帧封面" onError={()=>{setImage('');setError('封面未能加载，请重新取帧')}}/>}{note&&<p className="field-note" role="status">{note}</p>}{error&&<p className="error-message" role="alert">{error}</p>}</div>
}
