import { cleanup,fireEvent,render,screen,waitFor } from '@testing-library/react'
import { afterEach,expect,it,vi } from 'vitest'
import * as http from '../lib/http'
import * as events from '../lib/jobEvents'
import LiveWorkspace from './LiveWorkspace'
vi.mock('../features/sources/SourcePlayer',()=>({default:()=>null}))
afterEach(()=>{cleanup();vi.restoreAllMocks()})
it('does not open an old source event stream when delayed analysis resolves after unmount',async()=>{
  let release!:(value:unknown)=>void
  const deferred=new Promise(resolve=>{release=resolve})
  vi.spyOn(http,'api').mockImplementation(async(path)=>{
    if(path.includes('/analysis-runs/'))return await deferred as never
    if(path.endsWith('/transcript'))throw new http.ApiError(404,'empty','empty')
    if(path.endsWith('/analysis'))return {items:[{id:'run',state:'failed',candidates:[]}]} as never
    if(path.startsWith('/jobs'))return {items:[{id:'old-job',state:'running'}]} as never
    return {items:[]} as never
  })
  const subscribe=vi.spyOn(events,'subscribeJob').mockReturnValue(()=>{})
  const source={id:'old',name:'旧场次',mode:'local',duration_ms:75000,metadata:{}} as Parameters<typeof LiveWorkspace>[0]['source']
  const view=render(<LiveWorkspace source={source} onSourceChanged={()=>{}}/>)
  await waitFor(()=>expect(http.api).toHaveBeenCalledWith('/analysis-runs/run',expect.anything()))
  view.unmount();release({items:[]})
  await new Promise(resolve=>setTimeout(resolve,0))
  expect(subscribe).not.toHaveBeenCalled()
})
it('creates a manual range on a silent local source without inventing captions',async()=>{
  vi.spyOn(http,'api').mockImplementation(async path=>{if(path.endsWith('/transcript'))throw new http.ApiError(404,'empty','empty');return {items:[]} as never})
  const post=vi.spyOn(http,'post').mockImplementation(async(_path,body)=>({id:'clip',revision_id:'r',number:1,document:(body as {document:unknown}).document,document_hash:'h',active_render_id:null,approved_revision_id:null}) as never)
  const source={id:'silent',name:'无声商品展示',mode:'local',duration_ms:75000,metadata:{},rights:{status:'review_needed'}} as Parameters<typeof LiveWorkspace>[0]['source']
  render(<LiveWorkspace source={source} onSourceChanged={()=>{}}/>)
  fireEvent.click(await screen.findByRole('button',{name:'手动选段'}))
  await screen.findByRole('dialog',{name:'编辑切片'})
  expect(post.mock.calls[0][0]).toBe('/sources/silent/clips')
  const body=post.mock.calls[0][1] as {document:{cues:unknown[];range:{start_ms:number;end_ms:number}}}
  expect(body.document.cues).toEqual([])
  expect(body.document.range).toEqual({start_ms:0,end_ms:60000})
})
