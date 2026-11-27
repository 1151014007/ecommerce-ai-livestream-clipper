import {expect,it,vi} from 'vitest'
import {unzipSync} from 'fflate'
import * as renderer from './localRenderer'
import * as http from '../lib/http'
import {exportLocalBatch} from './exportBatch'
import {validateBatch} from './exportBatch'
import {ArchiveWriter,BlobSink} from './zipWriter'
import type {Clip} from '../features/clips/types'
import type {Source} from '../features/sources/api'
it('preserves one successful clip and an explicit failed entry when a later render fails',async()=>{
  const clips=[{id:'a',document:{source_id:'s'},revision_id:'r1'},{id:'b',document:{source_id:'s'},revision_id:'r2'}] as Clip[]
  vi.spyOn(renderer,'renderLocalClip').mockResolvedValueOnce({files:{'video.mp4':new Uint8Array([1,2,3])},receipt:{id:'receipt',clip_revision_id:'r1',revision_hash:'a'.repeat(64),source_sha256:'a'.repeat(64),encoding:'exact_h264_aac',media:{width:320,height:180,duration_ms:1000,video_codec:'h264',audio_codec:'aac'},files:{'video.mp4':{sha256:'a'.repeat(64),size_bytes:3}},verification:'client_reported'} as renderer.LocalRenderResult['receipt']}).mockRejectedValueOnce(new Error('原片已断开'))
  vi.spyOn(http,'post').mockResolvedValue({})
  const sink=new BlobSink(),writer=new ArchiveWriter(sink)
  const report=await exportLocalBatch(clips,{id:'s',sha256:'a'.repeat(64),size_bytes:3} as Source,writer,'exact',new AbortController().signal,()=>{})
  await writer.finish()
  const files=unzipSync(new Uint8Array(await sink.blob().arrayBuffer()))
  expect(files['clip-a/video.mp4']).toEqual(new Uint8Array([1,2,3]));expect(report.completed).toHaveLength(1);expect(report.failed).toHaveLength(1)
  const manifest=JSON.parse(new TextDecoder().decode(files['manifest.json']))
  expect(manifest.failed[0].clip_id).toBe('b');expect(manifest.completed[0].verification).toBe('client_reported')
  vi.restoreAllMocks()
})
it('rejects eleven clips before starting media work',()=>{
  const source={id:'s'} as Source
  expect(()=>validateBatch(Array.from({length:11},()=>({document:{source_id:'s'}} as Clip)),source)).toThrow('1–10')
})
