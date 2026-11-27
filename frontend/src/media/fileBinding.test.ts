import { expect,it,vi } from 'vitest'
import { createHash } from 'node:crypto'
import { File as NodeFile } from 'node:buffer'
import { hashStream } from './hashFile'
import { bindSource,ensureSameFile,restoreBinding } from './fileBinding'

it('hashes actual bytes in bounded reads without a whole-file ArrayBuffer',async()=>{
  const size=24*1024**2,reads:number[]=[]
  const fake={name:'large.mp4',size,arrayBuffer:()=>{throw Error('whole file read')},slice:(start:number,end:number)=>{
    const length=Math.min(end,size)-start;reads.push(length)
    return {arrayBuffer:async()=>new Uint8Array(length).buffer}
  }} as unknown as File
  const digest=await hashStream(fake)
  expect(digest).toBe(createHash('sha256').update(new Uint8Array(size)).digest('hex'))
  expect(Math.max(...reads)).toBeLessThanOrEqual(4*1024**2)
  expect(reads.reduce((a,b)=>a+b,0)).toBe(size)
})
it('rejects oversized browser input before hashing or allocating media buffers',async()=>{
  const slice=vi.fn(()=>{throw new Error('media must not be read')})
  const file={name:'oversized.mp4',size:2*1024**3+1,slice} as unknown as File
  await expect(bindSource(file,new AbortController().signal)).rejects.toThrow('2 GiB')
  expect(slice).not.toHaveBeenCalled()
})

it('rejects a different file with the same name',async()=>{
  const original=new NodeFile(['original'],'replay.mp4') as unknown as File
  const other=new NodeFile(['modified'],'replay.mp4') as unknown as File
  const expected={sha256:await hashStream(original),size:original.size,name:original.name}
  await expect(ensureSameFile(other,expected,new AbortController().signal,hashStream)).rejects.toThrow('内容不一致')
})

it('restores missing or revoked handles as needs_local_file without prompting',async()=>{
  expect((await restoreBinding({fingerprint:{sha256:'a',size:10,name:'live.mp4'}})).state).toBe('needs_local_file')
  const getFile=vi.fn(),requestPermission=vi.fn()
  const result=await restoreBinding({fingerprint:{sha256:'a',size:10,name:'live.mp4'},handle:{getFile,
    queryPermission:async()=> 'denied',requestPermission}})
  expect(result.state).toBe('needs_local_file');expect(getFile).not.toHaveBeenCalled();expect(requestPermission).not.toHaveBeenCalled()
})
