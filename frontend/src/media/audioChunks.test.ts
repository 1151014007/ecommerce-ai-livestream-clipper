import { expect,it } from 'vitest'
import { chunkWindows,streamAudioChunks } from './audioChunks'

it('uses canonical relative time and a single output buffer with upload backpressure',async()=>{
  const windows=chunkWindows(75000,{target_ms:60000,overlap_ms:500})
  expect(windows).toEqual([{sequence:0,start_ms:0,end_ms:60000},{sequence:1,start_ms:59500,end_ms:75000}])
  let buffered=0,peak=0,uploaded=0
  await streamAudioChunks(windows,async()=>{buffered+=480000;peak=Math.max(peak,buffered);return new Uint8Array(480000)},
    async chunk=>{await Promise.resolve();uploaded+=chunk.data.byteLength;buffered-=chunk.data.byteLength},new AbortController().signal,
    {chunk_bytes:8*1024**2,total_bytes:256*1024**2})
  expect(uploaded).toBe(960000);expect(peak).toBe(480000)
})

it('stops before uploading an oversized chunk or processing after cancellation',async()=>{
  const signal=new AbortController()
  let uploads=0,extracts=0
  await expect(streamAudioChunks([{sequence:0,start_ms:0,end_ms:1000}],async()=>new Uint8Array(9*1024**2),
    async()=>{uploads++},signal.signal,{chunk_bytes:8*1024**2,total_bytes:256*1024**2})).rejects.toThrow('音频块')
  signal.abort()
  await expect(streamAudioChunks([{sequence:0,start_ms:0,end_ms:1000}],async()=>{extracts++;return new Uint8Array(10)},
    async()=>{uploads++},signal.signal,{chunk_bytes:8*1024**2,total_bytes:256*1024**2})).rejects.toThrow()
  expect(uploads).toBe(0);expect(extracts).toBe(0)
})
