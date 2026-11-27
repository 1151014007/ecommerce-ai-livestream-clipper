import { api,post } from '../../lib/http'
import type { Source } from './api'
import { bindSource,rememberBinding,persistBinding } from '../../media/fileBinding'
import type { LocalHandle,LocalSourceBinding } from '../../media/fileBinding'
import { extractAudioChunks,chunkWindows } from '../../media/audioChunks'

type ServerLimits={audio_chunk_target_ms:number;overlap_ms:number;audio_chunk_max_bytes:number;audio_total_max_bytes:number}
export async function prepareLocal(file:File,signal:AbortSignal,onStatus:(s:string)=>void,handle?:LocalHandle,source?:Source){
  onStatus('在本机校验文件并读取视频信息…')
  return bindSource(file,signal,handle,source?{sha256:source.sha256!,size:source.size_bytes!,name:source.filename}:undefined)
}
export async function importLocal(binding:LocalSourceBinding,name:string,rights:boolean,signal:AbortSignal,
  onStatus:(s:string)=>void,onCreated:(s:Source)=>void,existing?:Source){
  const item=existing||await post<Source>('/sources',{name,mode:'local',filename:binding.file.name,
    sha256:binding.fingerprint.sha256,size_bytes:binding.file.size,duration_ms:binding.metadata.duration_ms,
    rights:{status:rights?'self_owned':'review_needed'}},{signal})
  rememberBinding(item.id,binding)
  await persistBinding(item.id,binding).catch(()=>{})
  onCreated(item)
  if(!binding.metadata.has_audio||item.metadata.audio_verified)return item
  const server=await api<ServerLimits>('/source-limits',{signal})
  const limits={target_ms:server.audio_chunk_target_ms,overlap_ms:server.overlap_ms,
    chunk_bytes:server.audio_chunk_max_bytes,total_bytes:server.audio_total_max_bytes}
  const windows=chunkWindows(binding.metadata.duration_ms,limits)
  const saved=await api<{items:{sequence:number}[]}>(`/sources/${item.id}/audio-chunks`,{signal})
  const present=new Set(saved.items.map(p=>p.sequence))
  // Extraction and upload are serialized; only one bounded audio buffer is retained.
  let uploaded=0
  await extractAudioChunks(binding,limits,async chunk=>{
    onStatus(`准备音频 ${chunk.sequence+1} / ${windows.length}`)
    if(!present.has(chunk.sequence)){
      const params=new URLSearchParams({start_ms:String(chunk.start_ms),end_ms:String(chunk.end_ms),sha256:chunk.sha256,format:'mp3'})
      await api(`/sources/${item.id}/audio-chunks/${chunk.sequence}?${params}`,{method:'PUT',
        body:new Blob([chunk.data as Uint8Array<ArrayBuffer>],{type:'audio/mpeg'}),signal})
      uploaded+=chunk.data.byteLength
    }
  },signal)
  onStatus(`音频已校验，新增上传 ${(uploaded/1024**2).toFixed(2)} MiB`)
  return post<Source>(`/sources/${item.id}/audio-complete`,{expected_revision:item.revision,last_sequence:windows.length-1},{signal})
}
