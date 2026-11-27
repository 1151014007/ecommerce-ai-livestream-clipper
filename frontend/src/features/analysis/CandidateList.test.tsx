import { cleanup,render,screen } from '@testing-library/react'
import { afterEach,expect,it,vi } from 'vitest'
import CandidateList from './CandidateList'

afterEach(cleanup)
it('keeps an unconfirmed product as a suggestion and marks old transcript evidence',()=>{
  const run={id:'run-1',source_id:'s',state:'succeeded',transcript_revision_id:'old-rev',total_batches:1,completed_batches:1,failed_batches:0,
    candidates:[{id:'c',title:'相机开箱',reason:'有原话',start_ms:100,end_ms:4000,segment_ids:['a'],product_id:'product-1',
      category:'unboxing',review_flags:['product_confirmation_needed'],rank_score:60,evidence_quotes:[]}]}
  render(<CandidateList run={run} currentRevisionId="new-rev" proposals={[]} onSeek={vi.fn()} onReview={vi.fn()}/>)
  expect(screen.getByText('商品待确认')).toBeTruthy()
  expect(screen.getByText('候选引用旧版转写，请复核后使用')).toBeTruthy()
  expect(screen.queryByText('已确认归属')).toBeNull()
})
