import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react'
import {afterEach,expect,it,vi} from 'vitest'
import * as http from '../../lib/http'
import JobDrawer from './JobDrawer'
afterEach(()=>{cleanup();vi.restoreAllMocks()})
it('recovers only a selected failed task and keeps reviewed analysis outcomes explicit',async()=>{
  const jobs=[{id:'render',kind:'render',state:'failed',event_seq:1,result:{}},{id:'analysis',kind:'analyze',state:'failed',event_seq:2,result:{candidate_reviews:{a:{decision:'accept'}}}}]
  vi.spyOn(http,'api').mockResolvedValue({items:jobs})
  const post=vi.spyOn(http,'post').mockResolvedValue({...jobs[0],state:'queued'})
  render(<JobDrawer onClose={()=>{}}/>)
  await screen.findByText('自动建议未通过，候选已人工复核')
  const recovery=screen.getAllByRole('button',{name:'恢复已保存检查点'})
  expect(recovery).toHaveLength(1)
  fireEvent.click(recovery[0])
  await waitFor(()=>expect(post).toHaveBeenCalledWith('/jobs/render/resume',{}))
})
it('shows a readable historical transcript without replacing the current draft',async()=>{
  vi.spyOn(http,'api').mockImplementation(async path=>path.includes('/transcript/revisions/')?{number:2,segments:[{text:'保留下来的历史原话'}]} as never:{items:[{id:'asr',source_id:'s',kind:'transcribe',state:'succeeded',event_seq:2,result:{transcript_revision_id:'history',published_current:false}}]} as never)
  render(<JobDrawer onClose={()=>{}}/>)
  fireEvent.click(await screen.findByRole('button',{name:'查看历史转写'}))
  await screen.findByText('保留下来的历史原话')
  expect(screen.getByText('当前人工稿保持不变')).toBeTruthy()
})
it('requires an explicit provider decision and evidence before reconciling an unknown call',async()=>{
  vi.spyOn(http,'api').mockImplementation(async path=>path.endsWith('/calls')?{items:[{step_id:'step',step_key:'asr:one',request_key:'request',state:'unknown',reserved_credits:'100'}]} as never:{items:[{id:'asr',source_id:'s',kind:'transcribe',state:'needs_check',event_seq:2,result:{}}]} as never)
  const post=vi.spyOn(http,'post').mockResolvedValue({})
  render(<JobDrawer onClose={()=>{}}/>)
  fireEvent.click(await screen.findByRole('button',{name:'核对未知调用'}))
  const confirm=await screen.findByRole('button',{name:'记录核对结论'})
  expect((confirm as HTMLButtonElement).disabled).toBe(true)
  fireEvent.change(screen.getByLabelText('供应商核对结论'),{target:{value:'not_charged'}})
  fireEvent.change(screen.getByLabelText('核对依据'),{target:{value:'已在供应商控制台确认拒绝且未扣费'}})
  fireEvent.click(screen.getByLabelText('我已核对供应商账单和请求记录'))
  fireEvent.click(confirm)
  await waitFor(()=>expect(post).toHaveBeenCalledWith('/jobs/asr/calls/step/reconcile',expect.objectContaining({decision:'not_charged',confirmed:true})))
})
