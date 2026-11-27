import {withVideo} from './ffmpegRuntime'
import {mediaDuration} from './timebase'
import type {LocalSourceBinding} from './fileBinding'
import type {Clip,ClipDocument} from '../features/clips/types'
import {coverCaption} from './coverCanvas'
import {renderReceipt} from './renderReceipt'
import type {ClientReceipt,OutputMedia} from './renderReceipt'
export const MAX_CLIP_BYTES=64*1024**2
export async function renderLocalCover(binding:LocalSourceBinding|undefined,document:ClipDocument,expected:{sha256:string;size:number},signal:AbortSignal){
  assertRenderInput(binding,expected);signal.throwIfAborted()
  if(document.cover_ms<document.range.start_ms||document.cover_ms>=document.range.end_ms||document.cover_ms>=binding.metadata.duration_ms)throw new Error('封面时间不正确')
  const g=geometry(binding.metadata,document)
  const bytes=await withVideo(binding.file,signal,async(ffmpeg,path)=>{
    if(await ffmpeg.exec(['-v','error','-ss',(document.cover_ms/1000).toFixed(3),'-i',path,'-frames:v','1','-vf',g.filter,'-threads','1','cover.png'],120000,{signal}))throw new Error('真实视频帧提取失败')
    const value=await ffmpeg.readFile('cover.png');if(!(value instanceof Uint8Array)||value.byteLength>8*1024**2)throw new Error('封面文件超过大小限制')
    return value
  })
  return coverCaption(bytes,document.cover_text,signal)
}
export type LocalRenderResult={files:Record<string,Uint8Array>;receipt:ClientReceipt}
export const renderModeDescription=(mode:'exact'|'fast')=>mode==='exact'?'精确重编码，按所选边界与画面输出':'快速复制，切点受关键帧影响，可能提前或偏移'
export function validateVideoSize(size:number){if(size<=0||size>MAX_CLIP_BYTES)throw new Error('单条成片大小不能超过 64 MiB')}
export function assertRenderInput(binding:LocalSourceBinding|undefined,expected:{sha256:string;size:number}):asserts binding is LocalSourceBinding{
  if(!binding)throw new Error('请先重新连接原视频，再开始本机导出')
  if(binding.fingerprint.sha256!==expected.sha256||binding.fingerprint.size!==expected.size||binding.file.size!==expected.size)throw new Error('所选文件与原视频不一致，不能导出')
}
export function assertFastCompatible(doc:ClipDocument,info:{width:number;height:number}){
  if(doc.ratio!=='original'||doc.burn_subtitles||info.width>1280||info.height>720)throw new Error('快速模式仅支持 720p 以内原始比例、不烧录字幕的录像；需要裁切或字幕请使用精确模式')
}
function geometry(info:{width:number;height:number},doc:ClipDocument){
  const w=info.width,h=info.height;let cw:number,ch:number,ow:number,oh:number
  if(doc.ratio==='original'){cw=Math.floor(w/2)*2;ch=Math.floor(h/2)*2;const factor=Math.min(1,1280/cw,720/ch);ow=Math.max(2,Math.floor(cw*factor/2)*2);oh=Math.max(2,Math.floor(ch*factor/2)*2)}
  else{const [a,b]=doc.ratio.split(':').map(Number),r=a/b;cw=Math.floor(Math.min(w,h*r)/2)*2;ch=Math.floor(Math.min(h,w/r)/2)*2;const unit=Math.floor(Math.min(cw/a,ch/b,1280/a,720/b)/2)*2;if(unit<2)throw new Error('原片尺寸过小');ow=a*unit;oh=b*unit}
  const x=Math.max(0,Math.min(w-cw,Math.round((w*doc.crop_center.x-cw/2)/2)*2)),y=Math.max(0,Math.min(h-ch,Math.round((h*doc.crop_center.y-ch/2)/2)*2))
  return {filter:`crop=${cw}:${ch}:${x}:${y},scale=${ow}:${oh}:flags=lanczos,setsar=1`,width:ow,height:oh}
}
function stamp(ms:number,separator=','){const h=Math.floor(ms/3600000),m=Math.floor(ms/60000)%60,s=Math.floor(ms/1000)%60;return `${String(h).padStart(2,'0')}:${String(m).padStart(2,'0')}:${String(s).padStart(2,'0')}${separator}${String(ms%1000).padStart(3,'0')}`}
function captionFiles(doc:ClipDocument,width:number,height:number){
  const start=doc.range.start_ms,end=doc.range.end_ms
  const cues=doc.cues.filter(c=>c.end_ms>start&&c.start_ms<end).map(c=>({...c,start_ms:Math.max(start,c.start_ms)-start,end_ms:Math.min(end,c.end_ms)-start,text:c.text.replace(/\r/g,'').replace(/\0/g,'')}))
  const srt=cues.map((c,i)=>`${i+1}\n${stamp(c.start_ms)} --> ${stamp(c.end_ms)}\n${c.text}`).join('\n\n')+'\n'
  const vtt='WEBVTT\n\n'+cues.map(c=>`${stamp(c.start_ms,'.')} --> ${stamp(c.end_ms,'.')}\n${c.text}`).join('\n\n')+'\n'
  const assTime=(n:number)=>stamp(Math.floor(n/10)*10,'.').slice(0,-1)
  const plain=(s:string)=>s.replace(/\\/g,'＼').replace(/{/g,'｛').replace(/}/g,'｝').replace(/\n/g,'\\N')
  const ass=`[Script Info]\nScriptType: v4.00+\nPlayResX: ${width}\nPlayResY: ${height}\nWrapStyle: 0\n[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\nStyle: Default,Noto Sans CJK SC,${Math.max(12,Math.round(height*.035))},&H00FFFFFF,&H00FFFFFF,&H00333333,&H80000000,0,0,0,0,100,100,0,0,1,1,0,2,12,12,${Math.max(12,Math.round(height*.055))},1\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n`+cues.map(c=>`Dialogue: 0,${assTime(c.start_ms)},${assTime(c.end_ms)},Default,,0,0,0,,${plain(c.text)}`).join('\n')+'\n'
  return {srt,vtt,ass}
}
export async function renderLocalClip(binding:LocalSourceBinding|undefined,clip:Clip,options:{sha256:string;size:number;mode:'exact'|'fast'},signal:AbortSignal,onStage:(message:string)=>void=()=>{}):Promise<LocalRenderResult>{
  assertRenderInput(binding,options);signal.throwIfAborted()
  const doc=clip.document,start=doc.range.start_ms,end=doc.range.end_ms,duration=end-start
  if(!Number.isInteger(start)||!Number.isInteger(end)||start<0||duration<=0||duration>60000||end>binding.metadata.duration_ms||doc.cover_ms<start||doc.cover_ms>=end)throw new Error('切片范围无效，最长 60 秒')
  if(options.mode==='fast')assertFastCompatible(doc,binding.metadata)
  const g=geometry(binding.metadata,doc),captions=captionFiles(doc,g.width,g.height)
  const encoded=await withVideo(binding.file,signal,async(ffmpeg,path)=>{
    let filters=g.filter+',fps=30'
    if(options.mode==='exact'&&doc.burn_subtitles&&doc.cues.length){onStage('读取本地中文字体…');const response=await fetch('/fonts/NotoSansCJKsc-Regular.otf',{signal});if(!response.ok)throw new Error('中文字体未能加载');const font=new Uint8Array(await response.arrayBuffer());if(font.byteLength>20*1024**2)throw new Error('字体文件超出限制');await ffmpeg.createDir('/fonts');await ffmpeg.writeFile('/fonts/Noto.otf',font,{signal});await ffmpeg.writeFile('captions.ass',new TextEncoder().encode(captions.ass),{signal});filters+=',subtitles=filename=captions.ass:fontsdir=/fonts'}
    onStage(options.mode==='exact'?'正在精确编码…':'正在复制视频流…')
    const args=['-v','error','-ss',(start/1000).toFixed(3),'-i',path,'-t',(duration/1000).toFixed(3),'-map','0:v:0','-map','0:a:0?','-map_metadata','-1','-sn','-dn']
    if(options.mode==='exact')args.push('-vf',filters,'-c:v','libx264','-preset','ultrafast','-crf','23','-maxrate','4M','-bufsize','8M','-pix_fmt','yuv420p','-threads','1','-c:a','aac','-b:a','128k','-af','aresample=async=1:first_pts=0')
    else args.push('-c','copy')
    args.push('-fs',String(MAX_CLIP_BYTES),'-movflags','+faststart','video.mp4')
    if(await ffmpeg.exec(args,300000,{signal}))throw new Error('本机编码未完成，请检查文件或缩短片段')
    onStage('校验成片与提取封面…')
    const code=await ffmpeg.ffprobe(['-v','error','-show_format','-show_streams','-of','json','video.mp4','-o','render-info.json'],30000,{signal})
    if(code!==0&&code!==-1)throw new Error('成片元数据无法读取')
    const metadata=await ffmpeg.readFile('render-info.json');const raw=JSON.parse(typeof metadata==='string'?metadata:new TextDecoder().decode(metadata))
    const video=raw.streams.find((s:{codec_type:string})=>s.codec_type==='video'),audio=raw.streams.find((s:{codec_type:string})=>s.codec_type==='audio')
    const media:OutputMedia={width:video?.width,height:video?.height,duration_ms:mediaDuration(raw.format,raw.streams),video_codec:video?.codec_name,audio_codec:audio?.codec_name||null}
    if(media.video_codec!=='h264'||![null,'aac'].includes(media.audio_codec)||media.duration_ms>60000||media.width>1280||media.height>720||(options.mode==='exact'&&(Math.abs(media.duration_ms-duration)>50||media.width!==g.width||media.height!==g.height||!!media.audio_codec!==binding.metadata.has_audio)))throw new Error('成片尺寸、时长或音轨核验失败')
    if(await ffmpeg.exec(['-v','error','-xerror','-i','video.mp4','-map','0:v:0','-map','0:a:0?','-f','null','-'],300000,{signal}))throw new Error('本机成片无法完整解码')
    if(await ffmpeg.exec(['-v','error','-ss',(doc.cover_ms/1000).toFixed(3),'-i',path,'-frames:v','1','-vf',g.filter,'-threads','1','cover.png'],120000,{signal}))throw new Error('封面取帧失败')
    const mp4=await ffmpeg.readFile('video.mp4'),cover=await ffmpeg.readFile('cover.png')
    if(!(mp4 instanceof Uint8Array)||!(cover instanceof Uint8Array))throw new Error('成片文件类型不正确')
    validateVideoSize(mp4.byteLength);if(cover.byteLength>8*1024**2)throw new Error('封面大小超限')
    return {mp4,cover,media}
  })
  signal.throwIfAborted();onStage('整理字幕、文案与回执…')
  const text=new TextEncoder(),files:Record<string,Uint8Array>={'video.mp4':encoded.mp4,'cover.png':await coverCaption(encoded.cover,doc.cover_text,signal),
    'subtitles.srt':text.encode(captions.srt),'subtitles.vtt':text.encode(captions.vtt),'copy.md':text.encode(`# ${doc.title}\n\n${doc.copy||doc.cues.map(c=>c.text).join(' ')}\n`),
    'edit.json':text.encode(JSON.stringify({schema:'live-clip-edit/v1',clip_id:clip.id,revision_id:clip.revision_id,revision_hash:clip.document_hash,source_sha256:options.sha256,document:doc},null,2))}
  return {files,receipt:await renderReceipt(clip,options.sha256,options.mode,encoded.media,files,signal)}
}
