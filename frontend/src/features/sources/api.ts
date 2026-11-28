import { api, post } from '../../lib/http'
import { createSHA256 } from 'hash-wasm'

export type Source = {id:string; name:string; filename:string; mode:'local'|'uploaded'; revision:number;
  revision_id:string|null; duration_ms:number|null; size_bytes:number|null; sha256:string|null;
  verification:'pending'|'client_reported'|'server_decoded'; metadata:{width?:number;height?:number;browser_playable?:boolean;pts_start_seconds?:string;audio_verified?:boolean;audio_chunks?:number;audio_bytes?:number};
  created_at:string; rights_version?:number; rights:{status:string;author?:string;source_url?:string;license?:string;note?:string}}
export type Upload = {id:string;part_size:number;parts:number;received:{index:number;sha256:string}[]}

export async function hashFile(file:File, signal?:AbortSignal, progress?:(n:number)=>void) {
  const hash = await createSHA256(); hash.init()
  for (let offset=0; offset<file.size; offset+=4*1024**2) {
    signal?.throwIfAborted()
    hash.update(new Uint8Array(await file.slice(offset,offset+4*1024**2).arrayBuffer()))
    progress?.(Math.min(1,(offset+4*1024**2)/file.size))
  }
  return hash.digest('hex')
}

export async function uploadFile(source:Source, file:File, signal:AbortSignal, progress:(n:number)=>void) {
  const sha256 = await hashFile(file,signal)
  if(source.sha256&&(source.sha256!==sha256||source.size_bytes!==file.size))throw new Error('所选文件与原视频内容不一致，请选择原文件')
  const up = await post<Upload>(`/sources/${source.id}/uploads`,{size_bytes:file.size,sha256,expected_revision:source.revision},{signal})
  const received = new Set(up.received.map(p=>p.index))
  for (let i=0; i<up.parts; i++) {
    signal.throwIfAborted()
    if (!received.has(i)) await api(`/uploads/${up.id}/parts/${i}`,{method:'PUT',body:file.slice(i*up.part_size,(i+1)*up.part_size),signal})
    progress((i+1)/up.parts)
  }
  return post<Source>(`/uploads/${up.id}/complete`,{sha256},{signal})
}
