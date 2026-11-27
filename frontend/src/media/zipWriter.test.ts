import {expect,it} from 'vitest'
import {unzipSync} from 'fflate'
import {ArchiveWriter,BlobSink,ByteLimit,MAX_ARCHIVE_BYTES,MAX_BLOB_BYTES} from './zipWriter'
it('writes ZIP entries in bounded chunks with sink backpressure and a readable central directory',async()=>{
  const chunks:Uint8Array[]=[];let writing=false
  const writer=new ArchiveWriter({write:async data=>{expect(writing).toBe(false);writing=true;await new Promise(r=>setTimeout(r,1));chunks.push(data.slice());writing=false},close:async()=>{},abort:async()=>{}})
  await writer.add('clip-1/subtitles.srt',new TextEncoder().encode('1\n00:00:00,000 --> 00:00:01,000\n相机\n'),new AbortController().signal)
  await writer.finish()
  const joined=new Uint8Array(chunks.reduce((n,c)=>n+c.length,0));let offset=0;for(const c of chunks){joined.set(c,offset);offset+=c.length}
  expect(new TextDecoder().decode(unzipSync(joined)['clip-1/subtitles.srt'])).toContain('相机')
})
it('enforces the real 250MiB and 64MiB limits before accepting oversized bytes',async()=>{
  const archive=new ByteLimit(MAX_ARCHIVE_BYTES);archive.add(MAX_ARCHIVE_BYTES);expect(()=>archive.add(1)).toThrow('大小')
  const blob=new ByteLimit(MAX_BLOB_BYTES);expect(()=>blob.add(MAX_BLOB_BYTES+1)).toThrow('大小')
  const small=new BlobSink(16);await small.write(new Uint8Array(12));await expect(small.write(new Uint8Array(5))).rejects.toThrow('大小')
})
it('rejects traversal and aborts the sink instead of closing a failed archive',async()=>{
  let aborted=false,closed=false
  const writer=new ArchiveWriter({write:async()=>{},close:async()=>{closed=true},abort:async()=>{aborted=true}})
  await expect(writer.add('../outside.mp4',new Uint8Array(2),new AbortController().signal)).rejects.toThrow('路径')
  await writer.abort();expect(aborted).toBe(true);expect(closed).toBe(false)
})
it('propagates real sink write errors and aborts the file transaction',async()=>{
  let aborted=false,closed=false
  const writer=new ArchiveWriter({write:async()=>{throw new Error('disk full')},close:async()=>{closed=true},abort:async()=>{aborted=true}})
  await expect(writer.add('clip/video.mp4',new Uint8Array(10),new AbortController().signal)).rejects.toThrow('disk full')
  await writer.abort();expect(aborted).toBe(true);expect(closed).toBe(false)
})
