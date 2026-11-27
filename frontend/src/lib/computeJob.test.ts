import {expect,it,vi} from 'vitest'
import * as http from './http'
import {computeJob} from './computeJob'
it('refuses to submit a model request through a zero-cloud media action',async()=>{
  const post=vi.spyOn(http,'post').mockResolvedValue({id:'q',requests:1})
  await expect(computeJob('/render/quote',{},new AbortController().signal,()=>{})).rejects.toThrow('云模型')
  expect(post).toHaveBeenCalledTimes(1);vi.restoreAllMocks()
})
