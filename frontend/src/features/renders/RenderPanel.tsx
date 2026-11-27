import {useEffect,useRef,useState} from 'react'
import {Check,Film} from 'lucide-react'
import {api,post} from '../../lib/http'
import {computeJob} from '../../lib/computeJob'
import type {Clip} from '../clips/types'
import type {Artifact} from './types'
export default function RenderPanel({clip,sourceMode,onRendered,disabled=false}:{clip:Clip;sourceMode:'local'|'uploaded';onRendered:(clip:Clip)=>void;disabled?:boolean}){
  const [artifact,setArtifact]=useState<Artifact|null>(null),[state,setState]=useState(''),[error,setError]=useState(''),[jobId,setJobId]=useState('')
  const control=useRef<AbortController|null>(null)
  useEffect(()=>{const c=new AbortController();control.current=c;if(clip.active_render_id)api<Artifact>(`/artifacts/${clip.active_render_id}`,{signal:c.signal}).then(setArtifact).catch(e=>{if(!c.signal.aborted)setError(e.message)});return()=>c.abort()},[clip.active_render_id])
  async function render(){control.current?.abort();const c=new AbortController();control.current=c;setState('queued');setError('')
    try{const job=await computeJob(`/clips/${clip.id}/render/quote`,{expected_revision_id:clip.revision_id},c.signal,value=>{setJobId(value.id);setState(value.state)})
      const result=await api<Artifact>(`/artifacts/${job.result.artifact_id}`,{signal:c.signal});if(c.signal.aborted)return;setArtifact(result);setState('');onRendered(await api<Clip>(`/clips/${clip.id}`,{signal:c.signal}))
    }catch(e){if(!c.signal.aborted){setState('');setError((e as Error).message)}}
  }
  async function cancel(){try{if(jobId)await post(`/jobs/${jobId}/cancel`,{})}catch(e){setError((e as Error).message)}}
  return <fieldset className="editor-section render-panel"><legend>服务器成片 <small>精确重编码 · H.264 / AAC · 不调用云模型</small></legend>{sourceMode==='local'?<p className="field-note">原片在本机，使用本机导出。服务器渲染需要已上传原片。</p>:<><button type="button" className="button" disabled={!!state||disabled} onClick={render}><Film size={12}/>{state==='queued'?'等待渲染':state?'正在编码与核验':'渲染当前版本'}</button>{!!state&&jobId&&<button type="button" className="text-button" onClick={cancel}>取消任务</button>}</>}{disabled&&<p className="field-note">请先保存修改；下方预览属于已保存版本。</p>}{artifact&&<div className="render-result"><video controls src={`/api/v1/artifacts/${artifact.id}/files/video.mp4`} preload="metadata"/><p><Check size={11}/>服务器已解码核验 · {artifact.media.width}×{artifact.media.height} · {(artifact.media.duration_ms/1000).toFixed(2)}s</p><div className="artifact-links">{Object.keys(artifact.files).map(name=><a key={name} href={`/api/v1/artifacts/${artifact.id}/files/${name}`} download={name}>{name}</a>)}</div></div>}{error&&<p className="error-message" role="alert">{error}</p>}</fieldset>
}
