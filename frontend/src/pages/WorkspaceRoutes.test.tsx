import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react'
import {afterEach,expect,it,vi} from 'vitest'
import {MemoryRouter} from 'react-router-dom'
import AppRail from '../components/AppRail'
import WorkspaceRoutes from '../router'
import * as http from '../lib/http'
afterEach(()=>{cleanup();vi.restoreAllMocks()})
it('offers four working destinations and requests the next real source page',async()=>{
  const calls=vi.spyOn(http,'api').mockImplementation(async path=>{
    if(path.startsWith('/sources?'))return {items:[{id:'s',name:path.includes('offset=20')?'第二页录像':'第一页录像',metadata:{},mode:'local',duration_ms:1000,created_at:'2026-11-27'}],total:21} as never
    if(path==='/settings')return {cloud_enabled:false,text_model:'test',asr_model:'test'} as never
    return {items:[],total:0} as never
  })
  render(<MemoryRouter initialEntries={['/lives']}><AppRail user={{id:'u',username:'operator'}} onSignOut={()=>{}}/><WorkspaceRoutes/></MemoryRouter>)
  for(const label of ['直播','切片','导出','设置'])expect(screen.getByRole('link',{name:label})).toBeTruthy()
  await screen.findByText('第一页录像')
  fireEvent.click(screen.getByRole('button',{name:'下一页'}))
  await screen.findByText('第二页录像')
  expect(calls.mock.calls.some(([path])=>path.includes('offset=20'))).toBe(true)
  fireEvent.click(screen.getByRole('link',{name:'切片'}))
  await screen.findByRole('heading',{name:'切片'})
  fireEvent.click(screen.getByRole('link',{name:'设置'}))
  await screen.findByText('云模型调用已关闭')
  expect(screen.queryByText('未实现')).toBeNull()
})
it('opens an export directly and displays verification and the actual download link',async()=>{
  vi.spyOn(http,'api').mockResolvedValue({id:'export1',source_id:'s',state:'partial_failed',sha256:'a'.repeat(64),size_bytes:1000,manifest:{completed:[{clip_id:'c',title:'机身讲解',verification:'server_decoded',source_verification:'client_reported',files:[]}],failed:[{message:'原文件缺失'}]}} as never)
  render(<MemoryRouter initialEntries={['/exports/export1']}><WorkspaceRoutes/></MemoryRouter>)
  await screen.findByText('机身讲解')
  expect(screen.getByRole('link',{name:'下载内容包'}).getAttribute('href')).toBe('/api/v1/exports/export1/file')
  await waitFor(()=>expect(screen.getByText(/来源指纹由浏览器报告/)).toBeTruthy())
})
