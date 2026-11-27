import {expect,it,vi} from 'vitest'
import * as http from './http'
import {computeJob} from './computeJob'
it('refuses to submit a model request through a zero-cloud media action',async()=>{
  const post=vi.spyOn(http,'post').mockResolvedValue({id:'q',requests:1})
  await expect(computeJob('/render/quote',{},new AbortController().signal,()=>{})).rejects.toThrow('云模型')
  expect(post).toHaveBeenCalledTimes(1);vi.restoreAllMocks()
})
it('uses the immutable input hash for package retries and returns an explicitly allowed partial package',async()=>{
  const post=vi.spyOn(http,'post').mockResolvedValueOnce({id:'q',requests:0,input_hash:'a'.repeat(64)}).mockResolvedValueOnce({id:'j',state:'partial_failed',result:{export_id:'bundle'},event_seq:4})
  const result=await computeJob('/exports/quote',{},new AbortController().signal,()=>{},{stablePrefix:'package:',allowPartial:true})
  expect(result.result.export_id).toBe('bundle')
  expect((post.mock.calls[1][2]!.headers as Record<string,string>)['Idempotency-Key']).toBe('package:'+'a'.repeat(64))
  vi.restoreAllMocks()
})
