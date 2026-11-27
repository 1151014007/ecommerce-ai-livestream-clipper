type Stream={codec_type?:string;start_time?:string|number;duration?:string|number}
export function mediaDuration(format:{duration?:string|number;start_time?:string|number},streams:Stream[]) {
  const tracks=streams.filter(s=>['video','audio'].includes(s.codec_type||''))
  const known=tracks.map(s=>({start:Number(s.start_time),duration:Number(s.duration)}))
  if(known.length&&known.every(s=>Number.isFinite(s.start)&&Number.isFinite(s.duration)&&s.duration>0)){
    return Math.round((Math.max(...known.map(s=>s.start+s.duration))-Math.min(...known.map(s=>s.start)))*1000)
  }
  const duration=Number(format.duration)
  if(!Number.isFinite(duration)||duration<=0)throw new Error('视频时长信息不完整')
  return Math.round(duration*1000)
}
