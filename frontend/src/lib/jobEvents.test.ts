import { expect,it,vi } from 'vitest'
import { subscribeJob } from './jobEvents'

it('rejects repeated and late events after a project subscription is closed',()=>{
  let listener:(event:{data:string})=>void=()=>{}
  const close=vi.fn()
  vi.stubGlobal('EventSource',class {addEventListener(_key:string,cb:typeof listener){listener=cb}close=close})
  const received=vi.fn()
  const stop=subscribeJob('job-a',received)
  listener({data:JSON.stringify({seq:1,event:'running',data:{state:'running'}})})
  listener({data:JSON.stringify({seq:1,event:'running',data:{state:'running'}})})
  stop()
  listener({data:JSON.stringify({seq:2,event:'succeeded',data:{state:'succeeded'}})})
  expect(received).toHaveBeenCalledTimes(1)
  expect(close).toHaveBeenCalledOnce()
  vi.unstubAllGlobals()
})

it('closes a terminal task once and ignores the following reconnect error',()=>{
  let listener:(event:{data:string})=>void=()=>{}
  let instance:{onerror?:()=>void}|undefined
  const close=vi.fn(),received=vi.fn(),disconnected=vi.fn()
  vi.stubGlobal('EventSource',class{onerror?:()=>void;constructor(){instance=this}addEventListener(_key:string,cb:typeof listener){listener=cb}close=close})
  const stop=subscribeJob('partial',received,disconnected)
  listener({data:JSON.stringify({seq:3,event:'partial_failed',data:{state:'partial_failed'}})})
  instance?.onerror?.();stop()
  expect(received).toHaveBeenCalledOnce();expect(close).toHaveBeenCalledOnce();expect(disconnected).not.toHaveBeenCalled()
  vi.unstubAllGlobals()
})
