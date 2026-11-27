import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react'
import {afterEach,expect,it,vi} from 'vitest'
import * as imports from './importSession'
import {releaseBindings} from '../../media/fileBinding'
import SourcePlayer from './SourcePlayer'
afterEach(()=>{cleanup();releaseBindings();vi.restoreAllMocks()})
it('can rebind an uploaded source for local export after refresh using its original fingerprint',async()=>{
  const source={id:'s',name:'开箱',mode:'uploaded',revision:1,revision_id:'r',sha256:'a'.repeat(64),size_bytes:2,duration_ms:2000,filename:'original.mp4',verification:'server_decoded',metadata:{browser_playable:true,audio_verified:true},created_at:'',rights:{status:'self_owned'}} as const
  const file=new File(['xx'],'original.mp4')
  const connected={file,fingerprint:{sha256:source.sha256,size:2,name:file.name},metadata:{duration_ms:2000,has_audio:false,width:320,height:180,pts_start_seconds:0},url:'blob:bound',dispose:vi.fn()}
  const prepare=vi.spyOn(imports,'prepareLocal').mockResolvedValue(connected);vi.spyOn(imports,'importLocal').mockResolvedValue(source)
  const changed=vi.fn();render(<SourcePlayer source={source} onChanged={changed}/>)
  fireEvent.change(screen.getByLabelText('连接原片用于本机导出'),{target:{files:[file]}})
  await waitFor(()=>expect(changed).toHaveBeenCalledWith(source))
  expect(prepare.mock.calls[0][4]).toEqual(source)
})
