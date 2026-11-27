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
