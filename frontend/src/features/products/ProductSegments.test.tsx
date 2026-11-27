import { cleanup,fireEvent,render,screen,waitFor } from '@testing-library/react'
import { afterEach,expect,it,vi } from 'vitest'
import * as http from '../../lib/http'
import ProductSegments from './ProductSegments'

afterEach(()=>{cleanup();vi.restoreAllMocks()})
it('only associates selected sentences after an explicit confirmation',async()=>{
  const call=vi.spyOn(http,'api').mockResolvedValue({id:'product'})
  const product={id:'product',source_id:'source',sku:'CAM1',name:'运动相机',keywords:['相机'],confirmed:false,archived:false,
    version:0,segment_ids:[],transcript_revision_id:null}
  render(<ProductSegments sourceId="source" products={[product]} selectedIds={['sentence-a']} currentRevisionId="revision-1" onChanged={()=>{}}/>)
  expect(screen.getByText('台词未关联')).toBeTruthy();expect(call).not.toHaveBeenCalled()
  fireEvent.click(screen.getByRole('button',{name:'关联所选台词'}))
  await waitFor(()=>expect(call).toHaveBeenCalledOnce())
  const body=JSON.parse(call.mock.calls[0][1]?.body as string)
  expect(body.segment_ids).toEqual(['sentence-a']);expect(body.expected_transcript_revision_id).toBe('revision-1')
})
