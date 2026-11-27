import { withVideo } from './ffmpegRuntime'
import type { LocalSourceBinding } from './fileBinding'
export async function normalizedPreview(binding:LocalSourceBinding,signal:AbortSignal,startMs=0){
  const start=Math.max(0,Math.min(startMs,binding.metadata.duration_ms-1))
  const duration=Math.min(60000,binding.metadata.duration_ms-start)
  const bytes=await withVideo(binding.file,signal,async(ffmpeg,path)=>{
    const code=await ffmpeg.exec(['-ss',String(start/1000),'-i',path,'-t',String(duration/1000),'-vf',"scale=w='min(720,iw)':h=-2",
      '-c:v','libx264','-preset','ultrafast','-crf','25','-pix_fmt','yuv420p','-c:a','aac','-b:a','96k',
      '-fs',String(64*1024**2),'-movflags','+faststart','preview.mp4'],120000,{signal})
    if(code)throw new Error('兼容预览未完成，请重新连接原视频')
    const data=await ffmpeg.readFile('preview.mp4')
    if(!(data instanceof Uint8Array)||data.byteLength>=64*1024**2)throw new Error('兼容预览超出大小限制')
    return data
  })
  signal.throwIfAborted()
  return {url:URL.createObjectURL(new Blob([bytes as Uint8Array<ArrayBuffer>],{type:'video/mp4'})),start_ms:start,end_ms:start+duration}
}
