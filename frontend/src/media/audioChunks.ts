import { sha256 } from 'hash-wasm'
import { withVideo } from './ffmpegRuntime'
import type { LocalSourceBinding } from './fileBinding'

export type Window={sequence:number;start_ms:number;end_ms:number}
export type AudioData=Window & {data:Uint8Array;sha256:string}
export type Limits={target_ms:number;overlap_ms:number;chunk_bytes:number;total_bytes:number}
export function chunkWindows(duration:number,limits:Pick<Limits,'target_ms'|'overlap_ms'>):Window[]{
  if(limits.target_ms<=limits.overlap_ms||limits.overlap_ms<0)throw new Error('音频分块参数无效')
  const windows:Window[]=[]
  for(let start=0;start<duration;){
    const end=Math.min(start+limits.target_ms,duration)
    windows.push({sequence:windows.length,start_ms:start,end_ms:end})
    if(end===duration)break
    start=end-limits.overlap_ms
  }
  return windows
}
export async function streamAudioChunks(windows:Window[],extract:(window:Window)=>Promise<Uint8Array>,
  onChunk:(chunk:AudioData)=>Promise<void>,signal:AbortSignal,limits:Pick<Limits,'chunk_bytes'|'total_bytes'>){
  let total=0
  for(const window of windows){
    signal.throwIfAborted()
    const data=await extract(window)
    signal.throwIfAborted()
    if(!data.byteLength||data.byteLength>limits.chunk_bytes)throw new Error('音频块大小超过限制')
    total+=data.byteLength
    if(total>limits.total_bytes)throw new Error('音频上传总量超过限制')
    await onChunk({...window,data,sha256:await sha256(data)})
    signal.throwIfAborted()
  }
  return total
}
export async function extractAudioChunks(binding:LocalSourceBinding,limits:Limits,onChunk:(chunk:AudioData)=>Promise<void>,signal:AbortSignal){
  if(!binding.metadata.has_audio)throw new Error('原视频没有音轨，可改用手工转写')
  return withVideo(binding.file,signal,async(ffmpeg,path)=>streamAudioChunks(chunkWindows(binding.metadata.duration_ms,limits),async window=>{
    // Input seeking is relative to the media start; PTS is diagnostic only.
    const code=await ffmpeg.exec(['-ss',String(window.start_ms/1000),'-i',path,'-t',String((window.end_ms-window.start_ms)/1000),
      '-vn','-ar','16000','-ac','1','-c:a','libmp3lame','-b:a','64k','-af','aresample=async=1:first_pts=0,apad,atrim=duration='+String((window.end_ms-window.start_ms)/1000)+',asetpts=PTS-STARTPTS','chunk.mp3'],120000,{signal})
    if(code)throw new Error('音频提取未完成，请检查视频或重新尝试')
    const bytes=await ffmpeg.readFile('chunk.mp3')
    await ffmpeg.deleteFile('chunk.mp3')
    if(!(bytes instanceof Uint8Array))throw new Error('音频提取结果无效')
    return bytes
  },onChunk,signal,limits))
}
