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
