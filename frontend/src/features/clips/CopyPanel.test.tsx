import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react'
import {afterEach,expect,it,vi} from 'vitest'
import * as http from '../../lib/http'
import * as events from '../../lib/jobEvents'
import CopyPanel from './CopyPanel'
afterEach(()=>{cleanup();vi.restoreAllMocks()})
it('shows exact references and requires explicit review before adopting a suggestion',async()=>{
  vi.spyOn(http,'api').mockResolvedValue({items:[{id:'out',base_revision_id:'r',current:true,value:{proposal:{titles:['打开包装。'],text:'查看打开包装的过程。',references:[{segment_id:'a',quote:'打开包装。'}]},flags:[],requires_review:true}}]})
  const post=vi.spyOn(http,'post').mockResolvedValue({id:'clip',revision_id:'r2'})
  render(<CopyPanel clip={{id:'clip',revision_id:'r',document:{transcript_revision_id:'t',segment_ids:['a']}} as Parameters<typeof CopyPanel>[0]['clip']} dirty={false} onAdopted={()=>{}}/>)
  await waitFor(()=>expect(screen.getByText('引用原话：打开包装。')).toBeTruthy())
  expect(screen.getByRole('button',{name:'采用为新版本'}).hasAttribute('disabled')).toBe(true)
  expect(post).not.toHaveBeenCalled()
  fireEvent.click(screen.getByLabelText('我已核对文案与原话、价格和活动信息'))
  fireEvent.click(screen.getByRole('button',{name:'采用为新版本'}))
  await waitFor(()=>expect(post).toHaveBeenCalledTimes(1))
  expect(post.mock.calls[0][0]).toBe('/clips/clip/copy/out/adopt')
})
it('recovers an already-completed idempotent submission without waiting for an event beyond its final cursor',async()=>{
  const subscribe=vi.spyOn(events,'subscribeJob').mockReturnValue(()=>{})
  vi.spyOn(http,'api').mockResolvedValue({items:[]})
  vi.spyOn(http,'post').mockResolvedValueOnce({id:'quote',requests:0,reserved_credits:'0'}).mockResolvedValueOnce({id:'job',state:'succeeded',event_seq:4})
  render(<CopyPanel clip={{id:'clip',revision_id:'r',document:{transcript_revision_id:'t',segment_ids:['a']}} as Parameters<typeof CopyPanel>[0]['clip']} dirty={false} onAdopted={()=>{}}/>)
  fireEvent.click(screen.getByRole('button',{name:'检查文案请求'}))
  await waitFor(()=>expect(screen.getByRole('button',{name:'确认并整理'})).toBeTruthy())
  fireEvent.click(screen.getByRole('button',{name:'确认并整理'}))
  await waitFor(()=>expect(screen.getByRole('button',{name:'检查文案请求'}).hasAttribute('disabled')).toBe(false))
  expect(subscribe).not.toHaveBeenCalled()
})
