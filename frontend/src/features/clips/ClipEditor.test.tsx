import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react'
import {afterEach,expect,it,vi} from 'vitest'
import * as http from '../../lib/http'
import ClipEditor from './ClipEditor'
afterEach(()=>{cleanup();vi.restoreAllMocks()})
it('saves canonical boundaries and crop only on explicit save, preserving the expected revision',async()=>{
  const doc={source_id:'s',range:{start_ms:19160,end_ms:25000},ratio:'original' as const,crop_center:{x:.5,y:.5},title:'This is the box.',cover_ms:20000,cues:[{id:'a',start_ms:19160,end_ms:20360,text:'This is the box.'}],copy:'',cover_text:'',burn_subtitles:true,segment_ids:[],transcript_revision_id:null,product_id:null}
  const clip={id:'c',revision_id:'r1',number:1,document:doc,document_hash:'abc',active_render_id:null,approved_revision_id:null}
  const api=vi.spyOn(http,'api').mockImplementation(async(_path,options)=>options?.method==='PUT'?{...clip,revision_id:'r2'} as never:{items:[]} as never)
  const writes=()=>api.mock.calls.filter(([,options])=>options?.method==='PUT')
  render(<ClipEditor clip={clip} sourceDurationMs={75000} onSaved={()=>{}} onClose={()=>{}} onSeek={()=>{}}/>)
  fireEvent.change(screen.getByLabelText('开始时间（秒）'),{target:{value:'19.5'}})
  fireEvent.change(screen.getByLabelText('画面比例'),{target:{value:'9:16'}})
  expect(writes()).toHaveLength(0)
  fireEvent.click(screen.getByRole('button',{name:'保存新版本'}))
  await waitFor(()=>expect(writes()).toHaveLength(1))
  const body=JSON.parse(writes()[0][1]!.body as string)
  expect(body.expected_revision_id).toBe('r1');expect(body.document.range.start_ms).toBe(19500);expect(body.document.ratio).toBe('9:16')
})
it('does not mark a document dirty when database JSON key order changes after rendering',()=>{
  vi.spyOn(http,'api').mockResolvedValue({items:[]})
  const doc={source_id:'s',range:{start_ms:0,end_ms:1000},ratio:'original' as const,crop_center:{x:.5,y:.5},title:'包装',cover_ms:500,cues:[],copy:'',cover_text:'',burn_subtitles:true,segment_ids:[],transcript_revision_id:null,product_id:null}
  const clip={id:'c',revision_id:'r',number:1,document:doc,document_hash:'a',active_render_id:null,approved_revision_id:null}
  const props={clip,sourceDurationMs:2000,onSaved:()=>{},onClose:()=>{},onSeek:()=>{}}
  const view=render(<ClipEditor {...props}/>)
  const reordered=Object.fromEntries(Object.entries(doc).reverse()) as typeof doc
  view.rerender(<ClipEditor {...props} clip={{...clip,document:reordered}}/>)
  expect(screen.getByRole('button',{name:'保存新版本'}).hasAttribute('disabled')).toBe(true)
})
it('keeps an unsaved edit until the operator explicitly discards it',async()=>{
  vi.spyOn(http,'api').mockResolvedValue({items:[]})
  const doc={source_id:'s',range:{start_ms:0,end_ms:1000},ratio:'original' as const,crop_center:{x:.5,y:.5},title:'包装',cover_ms:500,cues:[],copy:'',cover_text:'',burn_subtitles:true,segment_ids:[],transcript_revision_id:null,product_id:null}
  const close=vi.fn(),clip={id:'c',revision_id:'r',number:1,document:doc,document_hash:'a',active_render_id:null,approved_revision_id:null}
  render(<ClipEditor clip={clip} sourceDurationMs={2000} onSaved={()=>{}} onClose={close} onSeek={()=>{}}/>)
  fireEvent.change(screen.getByLabelText('切片标题'),{target:{value:'新标题'}})
  fireEvent.click(screen.getByRole('button',{name:'关闭切片编辑'}))
  expect(close).not.toHaveBeenCalled()
  fireEvent.click(await screen.findByRole('button',{name:'继续编辑'}))
  expect((screen.getByLabelText('切片标题') as HTMLInputElement).value).toBe('新标题')
  fireEvent.click(screen.getByRole('button',{name:'关闭切片编辑'}))
  fireEvent.click(await screen.findByRole('button',{name:'放弃未保存修改'}))
  expect(close).toHaveBeenCalledOnce()
})
