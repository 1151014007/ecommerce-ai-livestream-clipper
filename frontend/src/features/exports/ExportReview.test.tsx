import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react'
import {afterEach,expect,it,vi} from 'vitest'
import * as http from '../../lib/http'
import ExportReview from './ExportReview'
import * as computing from '../../lib/computeJob'
afterEach(()=>{cleanup();vi.restoreAllMocks()})
it('freezes review controls while a replacement summary is loading',async()=>{
  const clip={id:'c',revision_id:'r',number:1,active_render_id:'a',document:{source_id:'s',title:'商品实拍'}} as Parameters<typeof ExportReview>[0]['clip']
  const inspection={clip,source:{id:'s',rights:{status:'self_owned'}},artifact:{id:'a',media:{width:320,height:180,duration_ms:1000}},blocking:[],review_digest:'b'.repeat(64)}
  let count=0,release!:(value:unknown)=>void
  vi.spyOn(http,'api').mockImplementation(async path=>{
    if(!path.endsWith('/export-review'))return {items:[]} as never
    if(count++===0)return inspection as never
    return await new Promise<unknown>(resolve=>{release=resolve}) as never
  })
  render(<ExportReview clip={clip} dirty={false} onChanged={()=>{}}/>)
  await screen.findByText('服务器已解码核验')
  fireEvent.click(screen.getByRole('button',{name:'刷新审核信息'}))
  await waitFor(()=>expect(release).toBeTruthy())
  expect((screen.getByLabelText('我已核对录像使用权及来源信息') as HTMLInputElement).disabled).toBe(true)
  release(inspection)
})
it('binds explicit content and rights confirmation to the exact review digest and artifact',async()=>{
  const clip={id:'c',revision_id:'r',number:1,active_render_id:'a',document:{source_id:'s',title:'商品实拍'}}
  const inspection={clip,source:{id:'s',rights_version:0,rights:{status:'self_owned'}},artifact:{id:'a',verification:'server_decoded',media:{width:320,height:180,duration_ms:1000},files:{'video.mp4':{sha256:'c'.repeat(64),size_bytes:2000}}},blocking:[],review_digest:'b'.repeat(64)}
  vi.spyOn(http,'api').mockImplementation(async path=>path.endsWith('/export-review')?inspection as never:{items:[]} as never)
  const post=vi.spyOn(http,'post').mockResolvedValue({id:'approval',clip_id:'c',current:true})
  render(<ExportReview clip={clip as Parameters<typeof ExportReview>[0]['clip']} dirty={false} onChanged={()=>{}}/>)
  await waitFor(()=>expect(screen.getByText('服务器已解码核验')).toBeTruthy())
  const approve=screen.getByRole('button',{name:'确认当前版本'})
  expect(approve.hasAttribute('disabled')).toBe(true);expect(post).not.toHaveBeenCalled()
  fireEvent.click(screen.getByLabelText('我已检查本版本的画面、字幕、文案和商品归属'))
  fireEvent.click(screen.getByLabelText('我已核对录像使用权及来源信息'))
  fireEvent.click(approve)
  await waitFor(()=>expect(post).toHaveBeenCalled())
  expect(post.mock.calls[0][1]).toMatchObject({expected_revision_id:'r',artifact_id:'a',review_digest:'b'.repeat(64),reviewed_content:true,reviewed_rights:true})
})
it('aborts a pending upload when the editor closes and does not apply its result to another view',async()=>{
  const clip={id:'c',revision_id:'r',number:1,document:{source_id:'s',title:'商品实拍'}} as Parameters<typeof ExportReview>[0]['clip']
  let release!:(value:unknown)=>void,uploadSignal:AbortSignal|undefined
  const pending=new Promise(resolve=>{release=resolve})
  vi.spyOn(http,'api').mockImplementation(async(path,options)=>{
    if(options?.method==='PUT'){uploadSignal=options.signal as AbortSignal;return await pending as never}
    if(path.endsWith('/export-review'))return {clip,source:{id:'s',rights:{status:'self_owned'}},artifact:null,blocking:[],review_digest:null} as never
    if(path.endsWith('/local-receipts'))return {items:[{id:'receipt',stale:false,clip_revision_id:'r'}]} as never
    return {items:[]} as never
  })
  vi.spyOn(computing,'computeJob').mockResolvedValue({result:{artifact_id:'a'}} as never)
  const changed=vi.fn(),view=render(<ExportReview clip={clip} dirty={false} onChanged={changed}/>)
  await waitFor(()=>expect(screen.getByLabelText('上传本机成片 MP4')).toBeTruthy())
  fireEvent.change(screen.getByLabelText('上传本机成片 MP4'),{target:{files:[new File(['mp4'],'clip.mp4')]}})
  await waitFor(()=>expect(uploadSignal).toBeTruthy())
  view.unmount();const aborted=uploadSignal!.aborted;release({})
  await new Promise(resolve=>setTimeout(resolve,0))
  expect(aborted).toBe(true);expect(changed).not.toHaveBeenCalled()
})
