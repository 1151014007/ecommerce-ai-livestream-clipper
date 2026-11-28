import { useEffect,useRef,useState } from 'react'
import { FileVideo,FolderOpen } from 'lucide-react'
import {uploadFile,type Source} from './api'
import { currentBinding,rememberBinding,savedBinding,restoreBinding,pickLocalFile,supportsFileHandle } from '../../media/fileBinding'
import type { LocalSourceBinding,LocalHandle } from '../../media/fileBinding'
import { prepareLocal,importLocal } from './importSession'
import { normalizedPreview } from '../../media/localPreview'
import ServerPreview from './ServerPreview'

export default function SourcePlayer({source,onChanged,seekRequest,onTime}:{source:Source;onChanged:(s:Source)=>void;seekRequest?:{ms:number;serial:number;play?:boolean};onTime?:(ms:number)=>void}){
  const [binding,setBinding]=useState<LocalSourceBinding|undefined>(()=>currentBinding(source.id))
  const [status,setStatus]=useState(''),[error,setError]=useState(''),[busy,setBusy]=useState(false)
  const [forcePreview,setForcePreview]=useState(false)
  const [previewURL,setPreviewURL]=useState<string|undefined>(()=>currentBinding(source.id)?.preview?.url)
  const controller=useRef<AbortController|null>(null)
  const video=useRef<HTMLVideoElement>(null),pendingSeek=useRef<number|null>(null),pendingPlay=useRef(false)
  function applySeek(ms:number){pendingSeek.current=ms;if(video.current&&video.current.readyState>=1){video.current.currentTime=Math.max(0,(ms-(binding?.preview?.start_ms||0))/1000);pendingSeek.current=null;if(pendingPlay.current){pendingPlay.current=false;void video.current.play().catch(()=>setStatus('已定位，请点击播放'))}}}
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
    const target=Math.max(0,Math.min(seekRequest?.ms||0,(source.duration_ms||1)-1))
    pendingPlay.current=!!seekRequest?.play
    if(!binding||(!forcePreview&&Math.abs(binding.metadata.pts_start_seconds)<.001)){if(seekRequest){if(video.current)applySeek(target);else setStatus('请重新连接原视频后定位台词')}return}
    if(binding.preview&&target>=binding.preview.start_ms&&target<binding.preview.end_ms){setPreviewURL(binding.preview.url);if(seekRequest)applySeek(target);return}
    if(binding.metadata.has_audio&&!source.metadata.audio_verified)return
    let live=true
    const run=new AbortController();controller.current=run;setBusy(true);setStatus('正在准备兼容预览…')
    const start=Math.max(0,Math.min(target-5000,binding.metadata.duration_ms-60000))
    normalizedPreview(binding,run.signal,start).then(preview=>{
      if(run.signal.aborted){URL.revokeObjectURL(preview.url);return}
      if(binding.preview)URL.revokeObjectURL(binding.preview.url)
      binding.preview=preview;pendingSeek.current=target;setPreviewURL(preview.url);setStatus(`兼容预览 · ${(preview.start_ms/1000).toFixed(1)}–${(preview.end_ms/1000).toFixed(1)} 秒`)
    }).catch(e=>{if(live&&controller.current===run){setStatus(run.signal.aborted?'已停止准备兼容预览':'');if(!run.signal.aborted)setError(e.message)}}).finally(()=>{if(live&&controller.current===run)setBusy(false)})
    return()=>{live=false;run.abort()}
  },[source.id,binding,source.metadata.audio_verified,seekRequest?.serial,forcePreview])
  async function reconnect(file:File,handle?:LocalHandle){
    controller.current?.abort()
    const run=new AbortController();controller.current=run;setError('');setBusy(true)
    try{
      const original=source.mode==='uploaded'&&!source.revision_id?await uploadFile(source,file,run.signal,n=>setStatus('继续上传 '+Math.round(n*100)+'%')):source
      const connected=await prepareLocal(file,run.signal,setStatus,handle,original)
      rememberBinding(source.id,connected);setBinding(connected)
      const item=await importLocal(connected,original.name,original.rights.status!=='review_needed',run.signal,setStatus,()=>{},original)
      if(!run.signal.aborted){onChanged(item);setStatus('原视频已连接')}
    }catch(e){if(!run.signal.aborted)setError((e as Error).message)}finally{if(controller.current===run)setBusy(false)}
  }
  const url=binding&&(forcePreview||Math.abs(binding.metadata.pts_start_seconds)>=.001)?previewURL:source.mode==='local'?binding?.url:source.verification==='server_decoded'&&source.metadata.browser_playable&&Math.abs(Number(source.metadata.pts_start_seconds||0))<.001?`/api/v1/sources/${source.id}/media`:undefined
  return <div className="source-media-panel"><div className="source-preview">{url?<video ref={video} controls src={url} preload="metadata" onLoadedMetadata={()=>{if(pendingSeek.current!==null)applySeek(pendingSeek.current)}} onTimeUpdate={e=>onTime?.(Math.round(e.currentTarget.currentTime*1000)+(binding?.preview?.start_ms||0))} onError={()=>{if(binding&&!previewURL&&!forcePreview){setError('');setForcePreview(true)}else setError("视频暂时无法播放，请检查文件或重新连接")}}/>:source.mode==='uploaded'&&source.revision_id?<ServerPreview sourceId={source.id} seekRequest={seekRequest} onTime={onTime}/>:<div className="empty-preview"><FileVideo size={32}/><p>{source.mode==='local'?'原视频保留在本机':source.revision_id?'此视频需转换为浏览器可播放格式':'原视频尚未上传完成'}</p>{source.mode==='local'&&<label className="button reconnect-picker"><FolderOpen size={14}/>重新选择原视频<input aria-label="重新选择原视频文件" type="file" accept=".mp4,.mov,.mkv,.webm" disabled={busy} onClick={e=>{if(supportsFileHandle()){e.preventDefault();pickLocalFile().then(p=>reconnect(p.file,p.handle)).catch(err=>{if(err.name!=='AbortError')setError('无法重新连接文件')})}}} onChange={e=>{const file=e.target.files?.[0];if(file)void reconnect(file)}}/></label>}</div>}</div>
    {source.mode==='local'&&<div className="local-file-bar"><span className={'connection-dot '+(binding?'connected':'')}/><span>{binding?'本机文件已连接':'需要重新连接原文件'}</span><span>{source.metadata.audio_verified?`${source.metadata.audio_chunks} 个音频块已校验`:'音频待准备'}</span>{busy&&<button className="text-button" onClick={()=>controller.current?.abort()}>停止</button>}</div>}
    {source.mode==='uploaded'&&!binding&&<div className="local-file-bar"><span>需要本机导出时，可重新连接原片</span><label className="button reconnect-picker"><FolderOpen size={12}/>{source.revision_id?'连接原片':'继续上传原片'}<input aria-label={source.revision_id?'连接原片用于本机导出':'继续上传原视频文件'} type="file" accept=".mp4,.mov,.mkv,.webm" disabled={busy} onChange={e=>{const file=e.target.files?.[0];if(file)void reconnect(file)}}/></label></div>}
    {binding&&binding.metadata.has_audio&&!source.metadata.audio_verified&&<button className="button" disabled={busy} onClick={()=>reconnect(binding.file,binding.handle)}>继续准备音频</button>}
    {status&&<p className="media-status" role="status">{status}</p>}{error&&<p className="error-message media-status" role="alert">{error}</p>}
  </div>
}
