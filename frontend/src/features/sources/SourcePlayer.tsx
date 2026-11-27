import { useEffect,useRef,useState } from 'react'
import { FileVideo,FolderOpen } from 'lucide-react'
import type { Source } from './api'
import { currentBinding,rememberBinding,savedBinding,restoreBinding,pickLocalFile,supportsFileHandle } from '../../media/fileBinding'
import type { LocalSourceBinding,LocalHandle } from '../../media/fileBinding'
import { prepareLocal,importLocal } from './importSession'
import { normalizedPreview } from '../../media/localPreview'

export default function SourcePlayer({source,onChanged}:{source:Source;onChanged:(s:Source)=>void}){
  const [binding,setBinding]=useState<LocalSourceBinding|undefined>(()=>currentBinding(source.id))
  const [status,setStatus]=useState(''),[error,setError]=useState(''),[busy,setBusy]=useState(false)
  const [previewURL,setPreviewURL]=useState<string|undefined>(()=>currentBinding(source.id)?.preview?.url)
  const controller=useRef<AbortController|null>(null)
  useEffect(()=>{
    const run=new AbortController();controller.current=run
    if(source.mode==='local'&&!currentBinding(source.id)){
      savedBinding(source.id).then(async record=>{
        if(!record)return
        const restored=await restoreBinding(record)
        if(restored.state==='available'&&!run.signal.aborted){
          const connected=await prepareLocal(restored.file!,run.signal,setStatus,restored.handle,source)
          if(run.signal.aborted){connected.dispose();return}
          rememberBinding(source.id,connected);setBinding(connected);setStatus('')
        }
      }).catch(()=>{})
    }
    return()=>run.abort()
  },[source.id])
  useEffect(()=>{
    if(!binding||Math.abs(binding.metadata.pts_start_seconds)<.001)return
    if(binding.preview){setPreviewURL(binding.preview.url);return}
    if(binding.metadata.has_audio&&!source.metadata.audio_verified)return
    let live=true
    const run=new AbortController();controller.current=run;setBusy(true);setStatus('正在准备兼容预览…')
    normalizedPreview(binding,run.signal).then(preview=>{
      if(run.signal.aborted){URL.revokeObjectURL(preview.url);return}
      binding.preview=preview;setPreviewURL(preview.url);setStatus(preview.end_ms<binding.metadata.duration_ms?'兼容预览 · 前 60 秒':'兼容预览已就绪')
    }).catch(e=>{if(live){setStatus(run.signal.aborted?'已停止准备兼容预览':'');if(!run.signal.aborted)setError(e.message)}}).finally(()=>{if(live)setBusy(false)})
    return()=>{live=false;run.abort()}
  },[source.id,binding,source.metadata.audio_verified])
  async function reconnect(file:File,handle?:LocalHandle){
    controller.current?.abort()
    const run=new AbortController();controller.current=run;setError('');setBusy(true)
    try{
      const connected=await prepareLocal(file,run.signal,setStatus,handle,source)
      rememberBinding(source.id,connected);setBinding(connected)
      const item=await importLocal(connected,source.name,source.rights.status!=='review_needed',run.signal,setStatus,()=>{},source)
      onChanged(item);setStatus('原视频已连接')
    }catch(e){if(!run.signal.aborted)setError((e as Error).message)}finally{setBusy(false)}
  }
  const url=source.mode==='local'?(binding&&Math.abs(binding.metadata.pts_start_seconds)>=.001?previewURL:binding?.url):source.verification==='server_decoded'&&source.metadata.browser_playable?`/api/v1/sources/${source.id}/media`:undefined
  return <div className="source-media-panel"><div className="source-preview">{url?<video controls src={url} preload="metadata"/>:<div className="empty-preview"><FileVideo size={32}/><p>{source.mode==='local'?'原视频保留在本机':source.revision_id?'此视频需转换为浏览器可播放格式':'原视频尚未上传完成'}</p>{source.mode==='local'&&<label className="button reconnect-picker"><FolderOpen size={14}/>重新选择原视频<input aria-label="重新选择原视频文件" type="file" accept=".mp4,.mov,.mkv,.webm" disabled={busy} onClick={e=>{if(supportsFileHandle()){e.preventDefault();pickLocalFile().then(p=>reconnect(p.file,p.handle)).catch(err=>{if(err.name!=='AbortError')setError('无法重新连接文件')})}}} onChange={e=>{const file=e.target.files?.[0];if(file)void reconnect(file)}}/></label>}</div>}</div>
    {source.mode==='local'&&<div className="local-file-bar"><span className={'connection-dot '+(binding?'connected':'')}/><span>{binding?'本机文件已连接':'需要重新连接原文件'}</span><span>{source.metadata.audio_verified?`${source.metadata.audio_chunks} 个音频块已校验`:'音频待准备'}</span>{busy&&<button className="text-button" onClick={()=>controller.current?.abort()}>停止</button>}</div>}
    {status&&<p className="media-status" role="status">{status}</p>}{error&&<p className="error-message media-status" role="alert">{error}</p>}
  </div>
}
