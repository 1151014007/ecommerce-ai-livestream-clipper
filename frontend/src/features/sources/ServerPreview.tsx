import {useEffect,useRef,useState} from 'react'
import {Film} from 'lucide-react'
import {api,ApiError} from '../../lib/http'
import {computeJob} from '../../lib/computeJob'
import type {Artifact} from '../renders/types'
export default function ServerPreview({sourceId,seekRequest,onTime}:{sourceId:string;seekRequest?:{ms:number;serial:number;play?:boolean};onTime?:(ms:number)=>void}){
  const [artifact,setArtifact]=useState<Artifact|null>(null),[busy,setBusy]=useState(false),[note,setNote]=useState(''),[error,setError]=useState('')
  const control=useRef<AbortController|null>(null),video=useRef<HTMLVideoElement>(null),pending=useRef(0),play=useRef(false)
  function seek(value:Artifact){const target=Math.max(0,(seekRequest?.ms||0)-value.document.range.start_ms);pending.current=target;if(video.current&&video.current.readyState>=1){video.current.currentTime=target/1000;if(play.current){play.current=false;void video.current.play().catch(()=>{})}}}
  useEffect(()=>{const c=new AbortController();control.current?.abort();control.current=c;play.current=!!seekRequest?.play
    const target=seekRequest?.ms||0;setBusy(false)
    if(artifact&&artifact.document.range.start_ms<=target&&target<artifact.document.range.end_ms){seek(artifact);return()=>c.abort()}
    setArtifact(null);setNote('');api<Artifact>(`/sources/${sourceId}/preview?start_ms=${target}`,{signal:c.signal}).then(value=>{if(!c.signal.aborted){pending.current=target-value.document.range.start_ms;setArtifact(value)}}).catch(e=>{if(!c.signal.aborted&&!(e instanceof ApiError&&e.status===404))setError(e.message)})
    return()=>c.abort()
  },[sourceId,seekRequest?.serial])
  async function prepare(){control.current?.abort();const c=new AbortController();control.current=c;setBusy(true);setError('')
    try{const job=await computeJob(`/sources/${sourceId}/preview/quote`,{start_ms:Math.max(0,(seekRequest?.ms||0)-5000)},c.signal,j=>setNote(j.state==='queued'?'等待本地处理进程':'正在准备兼容预览…'))
      const value=await api<Artifact>(`/artifacts/${job.result.artifact_id}`,{signal:c.signal});if(!c.signal.aborted){pending.current=(seekRequest?.ms||0)-value.document.range.start_ms;setArtifact(value);setNote('')}}catch(e){if(!c.signal.aborted)setError((e as Error).message)}finally{if(control.current===c)setBusy(false)}
  }
  return <div className="server-preview">{artifact?<><video ref={video} controls preload="metadata" src={`/api/v1/artifacts/${artifact.id}/files/video.mp4`} onLoadedMetadata={e=>{e.currentTarget.currentTime=pending.current/1000;if(play.current){play.current=false;void e.currentTarget.play().catch(()=>{})}}} onTimeUpdate={e=>onTime?.(Math.round(e.currentTarget.currentTime*1000)+artifact.document.range.start_ms)}/><span className="server-preview-note">兼容预览 · {artifact.document.range.start_ms/1000}–{artifact.document.range.end_ms/1000}s</span></>:<div className="empty-preview"><Film size={28}/><p>原片需要兼容预览，单次最多 60 秒</p><button className="button" disabled={busy} onClick={prepare}>{busy?'正在处理…':'准备兼容预览'}</button></div>}{note&&<p className="media-status" role="status">{note}</p>}{error&&<p className="error-message media-status" role="alert">{error}</p>}</div>
}
