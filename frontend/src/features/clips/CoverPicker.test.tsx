import {cleanup,render,screen,waitFor} from '@testing-library/react'
import {afterEach,expect,it,vi} from 'vitest'
import * as http from '../../lib/http'
import CoverPicker from './CoverPicker'
afterEach(()=>{cleanup();vi.restoreAllMocks()})
it('clears the previous real-frame preview as soon as cover text changes',async()=>{
  vi.spyOn(http,'api').mockResolvedValue({items:[{id:'out',current:true,value:{artifact_id:'image'}}]})
  const clip={id:'c',revision_id:'r',document:{source_id:'s',range:{start_ms:0,end_ms:2000},cover_ms:500,cover_text:'原文字',ratio:'original',crop_center:{x:.5,y:.5}}} as Parameters<typeof CoverPicker>[0]['clip']
  const props={clip,source:{id:'s',mode:'uploaded'} as Parameters<typeof CoverPicker>[0]['source'],document:clip.document,dirty:false,onSeek:()=>{}}
  const view=render(<CoverPicker {...props}/>)
  await waitFor(()=>expect(screen.getByRole('img',{name:'真实视频帧封面'})).toBeTruthy())
  view.rerender(<CoverPicker {...props} dirty document={{...clip.document,cover_text:'新文字'}}/>)
  await waitFor(()=>expect(screen.queryByRole('img',{name:'真实视频帧封面'})).toBeNull())
})
