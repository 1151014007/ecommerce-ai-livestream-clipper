import {createSHA256} from 'hash-wasm'
import type {Clip} from '../features/clips/types'
export type OutputMedia={width:number;height:number;duration_ms:number;video_codec:'h264';audio_codec:'aac'|null}
export type ClientReceipt={id:string;clip_revision_id:string;revision_hash:string;source_sha256:string;encoding:'exact_h264_aac'|'fast_copy';verification:'client_reported';media:OutputMedia;files:Record<string,{sha256:string;size_bytes:number}>}
export async function fileFacts(files:Record<string,Uint8Array>,signal:AbortSignal){
  const facts:ClientReceipt['files']={}
  for(const [name,data] of Object.entries(files)){const h=await createSHA256();h.init();for(let i=0;i<data.length;i+=1024**2){signal.throwIfAborted();h.update(data.subarray(i,i+1024**2))}facts[name]={sha256:h.digest('hex'),size_bytes:data.byteLength}}
  return facts
}
export async function renderReceipt(clip:Clip,sourceHash:string,mode:'exact'|'fast',media:OutputMedia,files:Record<string,Uint8Array>,signal:AbortSignal):Promise<ClientReceipt>{
  return {id:crypto.randomUUID(),clip_revision_id:clip.revision_id,revision_hash:clip.document_hash,source_sha256:sourceHash,encoding:mode==='exact'?'exact_h264_aac':'fast_copy',verification:'client_reported',media,files:await fileFacts(files,signal)}
}
