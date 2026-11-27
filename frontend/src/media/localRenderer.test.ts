import {expect,it} from 'vitest'
import {assertRenderInput,MAX_CLIP_BYTES,renderModeDescription,validateVideoSize} from './localRenderer'
import type {LocalSourceBinding} from './fileBinding'
import type {ClipDocument} from '../features/clips/types'
it('rejects missing or same-name different-content files before opening a media worker',()=>{
  const expected={sha256:'a'.repeat(64),size:2}
  expect(()=>assertRenderInput(undefined,expected)).toThrow('重新连接')
  const binding={fingerprint:{sha256:'b'.repeat(64),size:2,name:'same.mp4'},file:new File(['xx'],'same.mp4')} as LocalSourceBinding
  expect(()=>assertRenderInput(binding,expected)).toThrow('不一致')
})
it('distinguishes exact transcoding from approximate keyframe copy and enforces output cap',()=>{
  expect(renderModeDescription('exact')).toContain('精确')
  expect(renderModeDescription('fast')).toContain('关键帧')
  expect(()=>validateVideoSize(MAX_CLIP_BYTES+1)).toThrow('64 MiB')
  expect(()=>validateVideoSize(MAX_CLIP_BYTES)).not.toThrow()
})
it('does not let fast copy silently omit crop or burned subtitles',async()=>{
  const {assertFastCompatible}=await import('./localRenderer')
  expect(()=>assertFastCompatible({ratio:'9:16',burn_subtitles:false} as ClipDocument,{width:320,height:240})).toThrow('快速')
  expect(()=>assertFastCompatible({ratio:'original',burn_subtitles:true} as ClipDocument,{width:320,height:240})).toThrow('快速')
})
