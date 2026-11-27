import { FFmpeg, FFFSType } from '@ffmpeg/ffmpeg'
import coreURL from '@ffmpeg/core?url'
import wasmURL from '@ffmpeg/core/wasm?url'
import { mediaDuration } from './timebase'

let active:symbol|null=null
const mediaListeners=new Set<()=>void>()
export const mediaBusy=()=>active!==null
export function subscribeMedia(listener:()=>void){mediaListeners.add(listener);return()=>{mediaListeners.delete(listener)}}
function notifyMedia(){mediaListeners.forEach(listener=>listener())}
export type VideoMetadata={duration_ms:number;width:number;height:number;pts_start_seconds:number;has_audio:boolean}
export async function withVideo<T>(file:File,signal:AbortSignal,action:(ffmpeg:FFmpeg,path:string)=>Promise<T>) {
  signal.throwIfAborted()
  if(active)throw new Error('另一个本机媒体任务正在处理，请稍后重试')
  const token=Symbol('media-worker');active=token;notifyMedia()
  const ffmpeg=new FFmpeg()
  let terminated=false
  const terminate=()=>{if(!terminated){terminated=true;ffmpeg.terminate();if(active===token){active=null;notifyMedia()}}}
  signal.addEventListener('abort',terminate,{once:true})
  try{
    await ffmpeg.load({coreURL,wasmURL},{signal})
    signal.throwIfAborted()
    await ffmpeg.createDir('/input')
    await ffmpeg.mount(FFFSType.WORKERFS,{files:[file]},'/input')
    return await action(ffmpeg,'/input/'+file.name)
  }finally{
    if(!terminated&&ffmpeg.loaded){try{await ffmpeg.unmount('/input')}catch{}}
    terminate();signal.removeEventListener('abort',terminate);if(active===token)active=null
  }
}

export async function probeLocalVideo(file:File,signal:AbortSignal):Promise<VideoMetadata> {
  return withVideo(file,signal,async(ffmpeg,path)=>{
    const code=await ffmpeg.ffprobe(['-v','error','-show_format','-show_streams','-of','json',path,'-o','metadata.json'],30000,{signal})
    // core 0.12.10 leaves ret=-1 after a successful ffprobe. A fresh, valid
    // output document is required below; other error codes remain failures.
    if(code!==0&&code!==-1)throw new Error('无法读取视频元数据，请检查原文件格式')
    const bytes=await ffmpeg.readFile('metadata.json')
    const value=JSON.parse(typeof bytes==='string'?bytes:new TextDecoder().decode(bytes))
    const video=value.streams.find((s:{codec_type:string})=>s.codec_type==='video')
    const duration=mediaDuration(value.format,value.streams)
    if(!video||duration<=0||duration>6*3600*1000)throw new Error('请选择 6 小时以内的有效视频')
    return {duration_ms:duration,width:video.width,height:video.height,
      pts_start_seconds:Number(value.format.start_time||0),has_audio:value.streams.some((s:{codec_type:string})=>s.codec_type==='audio')}
  })
}
