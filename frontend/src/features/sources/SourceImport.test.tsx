import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import SourceImport from './SourceImport'

afterEach(() => { cleanup(); vi.restoreAllMocks() })

it('keeps the selected file and title when upload fails, then allows retry', async () => {
  const imported = vi.fn()
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: false, status: 503, json: async () => ({message:'存储暂时不可用'}) }))
  render(<SourceImport onImported={imported} onClose={() => {}} />)
  fireEvent.change(screen.getByLabelText('直播名称'), {target:{value:'户外运动相机'}})
  fireEvent.change(screen.getByLabelText('原视频'), {target:{files:[new File(['test'], 'camera.mp4', {type:'video/mp4'})]}})
  fireEvent.submit(screen.getByRole('button', {name:'上传并创建'}).closest('form')!)
  await waitFor(() => expect(screen.getByRole('alert').textContent).toContain('存储暂时不可用'))
  expect((screen.getByLabelText('直播名称') as HTMLInputElement).value).toBe('户外运动相机')
  expect(screen.getByText('camera.mp4')).toBeTruthy()
  expect((screen.getByRole('button', {name:'上传并创建'}) as HTMLButtonElement).disabled).toBe(false)
  expect(imported).not.toHaveBeenCalled()
})
