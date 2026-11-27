import { expect,it } from 'vitest'
import { mediaDuration } from './timebase'

it('uses the common playable stream span for offset MP4 across ffprobe versions',()=>{
  const streams=[{codec_type:'video',start_time:'5',duration:'2'},
    {codec_type:'audio',start_time:'4.936',duration:'2.112'}]
  expect(mediaDuration({duration:'7',start_time:'4.936'},streams)).toBe(2112)
  expect(mediaDuration({duration:'2.112',start_time:'4.936'},streams)).toBe(2112)
})
it('keeps zero-origin media and audio containers without stream duration bounded',()=>{
  expect(mediaDuration({duration:'75',start_time:'0'},[{codec_type:'video',start_time:'0',duration:'75'}])).toBe(75000)
  expect(mediaDuration({duration:'60.084'},[{codec_type:'audio'}])).toBe(60084)
})
