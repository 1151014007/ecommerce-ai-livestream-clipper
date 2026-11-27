import {post} from '../lib/http'
import type {Clip} from '../features/clips/types'
import type {Source} from '../features/sources/api'
import {currentBinding} from './fileBinding'
import {renderLocalClip} from './localRenderer'
import {ArchiveWriter} from './zipWriter'
export const MAX_BATCH=10
export function validateBatch(clips:Clip[],source:Source){if(!clips.length||clips.length>MAX_BATCH)throw new Error('每批需要 1–10 条切片');if(clips.some(c=>c.document.source_id!==source.id))throw new Error('当前批次的原片不一致')}
export async function exportLocalBatch(clips:Clip[],source:Source,writer:ArchiveWriter,mode:'exact'|'fast',signal:AbortSignal,onStage:(index:number,message:string)=>void){
  validateBatch(clips,source)
  const completed:Record<string,unknown>[]=[],failed:{clip_id:string;revision_id:string;message:string}[]=[]
  for(let i=0;i<clips.length;i++){
    signal.throwIfAborted();const clip=clips[i]
    let result:Awaited<ReturnType<typeof renderLocalClip>>
    try{result=await renderLocalClip(currentBinding(source.id),clip,{sha256:source.sha256||'',size:source.size_bytes||0,mode},signal,message=>onStage(i,message))}
    catch(e){signal.throwIfAborted();const message=(e as Error).message;failed.push({clip_id:clip.id,revision_id:clip.revision_id,message});onStage(i,'未完成：'+message);continue}
    let receiptRecorded=true
    try{await post(`/clips/${clip.id}/local-receipts`,result.receipt,{signal})}catch{signal.throwIfAborted();receiptRecorded=false}
    onStage(i,'写入内容包…')
    const directory='clip-'+clip.id
    for(const [name,bytes] of Object.entries(result.files))await writer.add(directory+'/'+name,bytes,signal)
    completed.push({clip_id:clip.id,revision_id:clip.revision_id,revision_hash:clip.document_hash,directory,verification:'client_reported',
      source_range:clip.document.range,source_sha256:source.sha256,encoding:result.receipt.encoding,files:result.receipt.files,receipt:result.receipt,receipt_recorded:receiptRecorded})
    onStage(i,receiptRecorded?'成片已生成 · 浏览器回执已记录':'成片已生成 · 回执未同步，请保留包内清单')
  }
  if(!completed.length)throw new Error('没有片段完成，请检查原文件连接与各条错误后重试')
  const manifest={schema:'live-clip-package/v1',created_at:new Date().toISOString(),origin:'browser',verification:'client_reported',purpose:'review_preview',approved:false,
    note:'文件由浏览器生成；服务器未解码核验。快速复制的切点受关键帧影响。',source_rights:source.rights,completed,failed}
  await writer.add('manifest.json',new TextEncoder().encode(JSON.stringify(manifest,null,2)),signal)
  return {completed,failed}
}
