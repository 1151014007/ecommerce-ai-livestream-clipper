import { cleanup,fireEvent,render,screen,waitFor } from '@testing-library/react'
import { afterEach,expect,it,vi } from 'vitest'
import * as http from '../../lib/http'
import TranscriptPanel from './TranscriptPanel'

afterEach(()=>{cleanup();vi.restoreAllMocks()})
const doc={id:'rev-1',source_id:'source-1',number:1,origin:'asr',source_revision_id:'source-rev',segments:[
  {id:'a',start_ms:100,end_ms:1000,text:'第一句相机',timing_source:'provider_word',words:[],provenance:{}},
  {id:'b',start_ms:2100,end_ms:4000,text:'第二句包装',timing_source:'chunk',words:[],provenance:{}}]}

it('shows time provenance and seeks to the exact matching sentence after literal search',async()=>{
  vi.spyOn(http,'api').mockResolvedValue({revision_id:doc.id,items:[doc.segments[1]]})
  const seek=vi.fn()
  render(<TranscriptPanel sourceId="source-1" document={doc} activeMs={0} selectedIds={[]} onSelection={()=>{}} onSeek={seek} onSaved={()=>{}}/>)
  expect(screen.getByText('词级时间')).toBeTruthy();expect(screen.getByText('音频块范围')).toBeTruthy()
  fireEvent.change(screen.getByLabelText('搜索台词'),{target:{value:'包装'}})
  await waitFor(()=>expect(http.api).toHaveBeenCalled())
  fireEvent.click(screen.getByRole('button',{name:'定位台词 第二句包装'}))
  expect(seek).toHaveBeenCalledWith(2100)
})

it('renders a real empty state instead of sample transcript text',()=>{
  render(<TranscriptPanel sourceId="empty" document={null} activeMs={0} selectedIds={[]} onSelection={()=>{}} onSeek={()=>{}} onSaved={()=>{}}/>)
  expect(screen.getByText('还没有转写')).toBeTruthy()
  expect(screen.queryByText('第一句相机')).toBeNull()
})
it('ignores a delayed old search after the operator clears it',async()=>{
  let release!:(value:unknown)=>void
  vi.spyOn(http,'api').mockImplementation(()=>new Promise(resolve=>{release=resolve}) as never)
  render(<TranscriptPanel sourceId="source-1" document={doc} activeMs={0} selectedIds={[]} onSelection={()=>{}} onSeek={()=>{}} onSaved={()=>{}}/>)
  fireEvent.change(screen.getByLabelText('搜索台词'),{target:{value:'包装'}})
  await waitFor(()=>expect(release).toBeTruthy())
  fireEvent.change(screen.getByLabelText('搜索台词'),{target:{value:''}})
  release({items:[doc.segments[1]]})
  await new Promise(resolve=>setTimeout(resolve,0))
  expect(screen.getByRole('button',{name:'定位台词 第一句相机'})).toBeTruthy()
})
it('does not offer rows from a different query while the next search is pending',async()=>{
  let count=0
  vi.spyOn(http,'api').mockImplementation(async()=>{if(count++===0)return {items:[doc.segments[1]]} as never;return await new Promise(()=>{}) as never})
  render(<TranscriptPanel sourceId="source-1" document={doc} activeMs={0} selectedIds={[]} onSelection={()=>{}} onSeek={()=>{}} onSaved={()=>{}}/>)
  fireEvent.change(screen.getByLabelText('搜索台词'),{target:{value:'包装'}})
  await waitFor(()=>expect(screen.queryByRole('button',{name:'定位台词 第一句相机'})).toBeNull())
  await waitFor(()=>expect(http.api).toHaveBeenCalled())
  fireEvent.change(screen.getByLabelText('搜索台词'),{target:{value:'相机'}})
  expect(screen.queryByRole('button',{name:'定位台词 第二句包装'})).toBeNull()
  expect(screen.getByText('正在搜索台词…')).toBeTruthy()
})
