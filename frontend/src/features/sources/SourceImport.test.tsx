import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import SourceImport from './SourceImport'
import * as session from './importSession'
import type { LocalSourceBinding } from '../../media/fileBinding'
import type { Source } from './api'

afterEach(() => { cleanup(); vi.restoreAllMocks() })

it('keeps the selected file and title when upload fails, then allows retry', async () => {
  const imported = vi.fn()
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: false, status: 503, json: async () => ({message:'存储暂时不可用'}) }))
  render(<SourceImport onImported={imported} onClose={() => {}} />)
  fireEvent.click(screen.getByRole('button',{name:'上传原片'}))
  fireEvent.change(screen.getByLabelText('直播名称'), {target:{value:'户外运动相机'}})
  fireEvent.change(screen.getByLabelText('原视频'), {target:{files:[new File(['test'], 'camera.mp4', {type:'video/mp4'})]}})
  fireEvent.submit(screen.getByRole('button', {name:'上传并创建'}).closest('form')!)
  await waitFor(() => expect(screen.getByRole('alert').textContent).toContain('存储暂时不可用'))
  expect((screen.getByLabelText('直播名称') as HTMLInputElement).value).toBe('户外运动相机')
  expect(screen.getByText('camera.mp4')).toBeTruthy()
  expect((screen.getByRole('button', {name:'上传并创建'}) as HTMLButtonElement).disabled).toBe(false)
  expect(imported).not.toHaveBeenCalled()
})

it('submits a file obtained from the native handle picker without an input value',async()=>{
  const file=new File(['video'],'native.mp4',{type:'video/mp4'})
  Object.defineProperty(window,'showOpenFilePicker',{configurable:true,value:async()=>[{getFile:async()=>file}]})
  vi.spyOn(session,'prepareLocal').mockResolvedValue({} as LocalSourceBinding)
  vi.spyOn(session,'importLocal').mockResolvedValue({id:'source-from-handle'} as Source)
  try{
    const imported=vi.fn()
    render(<SourceImport onImported={imported} onClose={()=>{}}/>)
    fireEvent.change(screen.getByLabelText('直播名称'),{target:{value:'原声开箱'}})
    fireEvent.click(screen.getByLabelText('原视频'))
    await waitFor(()=>expect(screen.getByText('native.mp4')).toBeTruthy())
    fireEvent.click(screen.getByRole('button',{name:'连接并准备音频'}))
    await waitFor(()=>expect(imported).toHaveBeenCalledOnce())
  }finally{Reflect.deleteProperty(window,'showOpenFilePicker')}
})
