import {cleanup,render,waitFor} from '@testing-library/react'
import {afterEach,expect,it,vi} from 'vitest'
import * as http from '../../lib/http'
import ServerPreview from './ServerPreview'
afterEach(()=>{cleanup();vi.restoreAllMocks()})
it('does not replace the current source preview with an older delayed response',async()=>{
  let release!:(value:unknown)=>void
  vi.spyOn(http,'api').mockImplementation(async path=>{
    if(path.includes('/old/'))return await new Promise<unknown>(resolve=>{release=resolve}) as never
    return {id:'new-preview',document:{range:{start_ms:0,end_ms:1000}}} as never
  })
  const view=render(<ServerPreview sourceId="old"/>)
  await waitFor(()=>expect(release).toBeTruthy())
  view.rerender(<ServerPreview sourceId="new"/>)
  await waitFor(()=>expect(view.container.querySelector('video')?.getAttribute('src')).toContain('new-preview'))
  release({id:'old-preview',document:{range:{start_ms:0,end_ms:1000}}})
  await new Promise<unknown>(resolve=>setTimeout(resolve,0))
  expect(view.container.querySelector('video')?.getAttribute('src')).toContain('new-preview')
})
