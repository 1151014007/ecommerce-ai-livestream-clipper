import {test,expect} from '@playwright/test'
import {execFileSync} from 'node:child_process'
import {mkdirSync,readFileSync,writeFileSync} from 'node:fs'
import {resolve} from 'node:path'

test('WASM extraction preserves a delayed audio pulse and the canonical timeline',async({page})=>{
  const ffmpeg=process.env.CLIPPER_FFMPEG_BIN||'ffmpeg'
  const folder=resolve('../.local/audio-offset-test');mkdirSync(folder,{recursive:true})
  const input=resolve(folder,'synthetic-delayed-audio.mp4')
  execFileSync(ffmpeg,['-v','error','-y','-f','lavfi','-i','color=c=blue:s=160x90:r=25:d=2.5',
    '-itsoffset','1','-f','lavfi','-i','sine=frequency=1000:sample_rate=16000:duration=0.3',
    '-map','0:v','-map','1:a','-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac','-t','2.5',input])
  await page.goto('/login')
  const chunks=await page.evaluate(async(encoded)=>{
    const {bindSource}=await import('/src/media/fileBinding.ts')
    const {extractAudioChunks}=await import('/src/media/audioChunks.ts')
    const file=new File([Uint8Array.from(atob(encoded),c=>c.charCodeAt(0))],'synthetic-delayed-audio.mp4')
    const binding=await bindSource(file,new AbortController().signal)
    const chunks:{start_ms:number;end_ms:number;bytes:number[]}[]=[]
    await extractAudioChunks(binding,{target_ms:1500,overlap_ms:500,chunk_bytes:8*1024**2,total_bytes:256*1024**2},
      async chunk=>{chunks.push({start_ms:chunk.start_ms,end_ms:chunk.end_ms,bytes:Array.from(chunk.data)})},new AbortController().signal)
    binding.dispose();return chunks
  },readFileSync(input).toString('base64'))
  expect(chunks.slice(0,2).map(c=>c.start_ms)).toEqual([0,1000])
  function rms(data:Buffer,start:number,end:number){let sum=0,n=0;for(let i=Math.round(start*16000);i<Math.min(Math.round(end*16000),data.length/2);i++){const x=data.readInt16LE(i*2)/32768;sum+=x*x;n++}return Math.sqrt(sum/n)}
  const decoded=chunks.slice(0,2).map((chunk,i)=>{const path=resolve(folder,'chunk-'+i+'.mp3');writeFileSync(path,Buffer.from(chunk.bytes));return execFileSync(ffmpeg,['-v','error','-i',path,'-f','s16le','-ac','1','-ar','16000','-'])})
  expect(rms(decoded[0],.1,.8)).toBeLessThan(.002)
  expect(rms(decoded[0],1.05,1.2)).toBeGreaterThan(.03)
  expect(rms(decoded[1],.05,.2)).toBeGreaterThan(.03)
  expect(decoded[0].length/2/16000).toBeGreaterThanOrEqual(1.49)
  for(let i=2;i<chunks.length;i++){const path=resolve(folder,'silent-'+i+'.mp3');writeFileSync(path,Buffer.from(chunks[i].bytes));execFileSync(ffmpeg,['-v','error','-xerror','-i',path,'-f','null','-'])}
  const canonicalWordStart=chunks[0].start_ms+1000
  expect(canonicalWordStart).toBe(1000)
})
