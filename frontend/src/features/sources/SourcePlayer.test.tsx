import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react'
import {afterEach,expect,it,vi} from 'vitest'
import * as imports from './importSession'
import {releaseBindings} from '../../media/fileBinding'
import SourcePlayer from './SourcePlayer'
import * as bindings from '../../media/fileBinding'
import * as sourceApi from './api'
import * as previews from '../../media/localPreview'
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

const incomplete={id:'resume',name:'未完成讲解',mode:'local',revision:0,revision_id:null,sha256:'a'.repeat(64),size_bytes:2,duration_ms:2000,filename:'original.mp4',verification:'client_reported',metadata:{audio_verified:false},created_at:'',rights:{status:'self_owned'}} as const
function connected(){const file=new File(['xx'],'original.mp4');return {file,fingerprint:{sha256:incomplete.sha256,size:2,name:file.name},metadata:{duration_ms:2000,has_audio:true,width:320,height:180,pts_start_seconds:0},url:'blob:bound',dispose:vi.fn()}}
it('resumes missing audio explicitly on the same local source after handle restoration',async()=>{
  const binding=connected(),changed=vi.fn()
  vi.spyOn(bindings,'savedBinding').mockResolvedValue({fingerprint:binding.fingerprint,handle:{getFile:async()=>binding.file}})
  vi.spyOn(imports,'prepareLocal').mockResolvedValue(binding)
  const resume=vi.spyOn(imports,'importLocal').mockResolvedValue({...incomplete,metadata:{audio_verified:true}})
  render(<SourcePlayer source={incomplete} onChanged={changed}/>)
  fireEvent.click(await screen.findByRole('button',{name:'继续准备音频'}))
  await waitFor(()=>expect(changed).toHaveBeenCalledOnce())
  expect(resume.mock.calls[0][6]?.id).toBe(incomplete.id)
})
it('resumes an interrupted original upload on its existing source instead of creating a new source',async()=>{
  const item={...incomplete,mode:'uploaded' as const,verification:'pending' as const},binding=connected(),changed=vi.fn()
  const upload=vi.spyOn(sourceApi,'uploadFile').mockResolvedValue({...item,revision:1,revision_id:'r'})
  vi.spyOn(imports,'prepareLocal').mockResolvedValue(binding)
  vi.spyOn(imports,'importLocal').mockResolvedValue({...item,revision:1,revision_id:'r',metadata:{audio_verified:true}})
  render(<SourcePlayer source={item} onChanged={changed}/>)
  fireEvent.change(screen.getByLabelText('继续上传原视频文件'),{target:{files:[binding.file]}})
  await waitFor(()=>expect(changed).toHaveBeenCalledOnce())
  expect(upload.mock.calls[0][0].id).toBe(item.id)
})
it('uses a bounded compatibility preview after native browser decoding fails at zero PTS',async()=>{
  const binding=connected();bindings.rememberBinding(incomplete.id,binding)
  const preview=vi.spyOn(previews,'normalizedPreview').mockResolvedValue({url:'blob:compatible',start_ms:0,end_ms:2000})
  const {container}=render(<SourcePlayer source={{...incomplete,metadata:{audio_verified:true}}} onChanged={()=>{}}/>)
  fireEvent.error(container.querySelector('video')!)
  await waitFor(()=>expect(preview).toHaveBeenCalledOnce())
  await waitFor(()=>expect(container.querySelector('video')?.getAttribute('src')).toBe('blob:compatible'))
})
