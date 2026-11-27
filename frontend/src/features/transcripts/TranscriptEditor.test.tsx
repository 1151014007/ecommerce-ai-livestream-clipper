import { cleanup,fireEvent,render,screen,waitFor } from '@testing-library/react'
import { afterEach,expect,it,vi } from 'vitest'
import * as http from '../../lib/http'
import TranscriptEditor from './TranscriptEditor'
afterEach(()=>{cleanup();vi.restoreAllMocks()})
it('submits one immutable revision with canonical milliseconds and the expected head',async()=>{
  const doc={id:'rev1',number:1,origin:'asr',source_id:'s',source_revision_id:'r',segments:[{id:'line',start_ms:13100,end_ms:15000,text:'This is the box.',timing_source:'provider_word',words:[],provenance:{}}]}
  const saved=vi.fn(),api=vi.spyOn(http,'api').mockResolvedValue({...doc,id:'rev2',number:2})
  render(<TranscriptEditor sourceId="s" document={doc} segment={doc.segments[0]} durationMs={75000} onSaved={saved} onClose={()=>{}}/>)
  fireEvent.change(screen.getByLabelText('台词内容'),{target:{value:'This is the camera box.'}})
  fireEvent.click(screen.getByRole('button',{name:'保存校对'}))
  await waitFor(()=>expect(saved).toHaveBeenCalled())
  expect(api).toHaveBeenCalledTimes(1)
  expect(JSON.parse((api.mock.calls[0][1] as RequestInit).body as string)).toEqual({expected_revision_id:'rev1',segments:[{id:'line',start_ms:13100,end_ms:15000,text:'This is the camera box.'}]})
})
