import { expect,test } from '@playwright/test'
import { resolve } from 'node:path'
import { writeFileSync,mkdirSync } from 'node:fs'

test('real local video imports as decoded audio chunks and remains playable after reconnect',async({page})=>{
  const auth=await page.request.post('/api/v1/auth/login',{data:{username:'clipper-e2e',password:'isolated-e2e-password'}})
  expect(auth.ok()).toBeTruthy()
  await page.goto('/')
  await page.getByRole('button',{name:'导入录像',exact:true}).first().click()
  const name='SJ4000 · 真实原声开箱 '+Date.now()
  await page.getByLabel('直播名称').fill(name)
  const video=resolve('../.local/reference-media/sj4000-authorized-75s.mp4')
  await page.getByLabel('原视频').setInputFiles(video)
  await page.getByRole('button',{name:'连接并准备音频'}).click()
  await page.getByRole('button',{name:'暂停处理'}).click()
  await expect(page.getByRole('button',{name:'连接并准备音频'})).toBeEnabled()
  await page.getByRole('button',{name:'连接并准备音频'}).click()
  await Promise.race([page.getByRole('dialog').waitFor({state:'hidden',timeout:150000}),
    page.getByRole('alert').waitFor({state:'visible',timeout:150000}).then(async()=>{throw Error(await page.getByRole('alert').innerText())})])
  const response=await page.request.get('/api/v1/sources?q='+encodeURIComponent(name))
  const source=(await response.json()).items[0]
  expect(source.metadata.audio_verified).toBe(true)
  const chunks=(await (await page.request.get(`/api/v1/sources/${source.id}/audio-chunks`)).json()).items
  expect(chunks).toHaveLength(2)
  expect(chunks.reduce((n:number,c:{size_bytes:number})=>n+c.size_bytes,0)).toBeLessThan(1024**2)
  expect((await page.request.get(`/api/v1/sources/${source.id}/media`)).status()).toBe(409)
  await expect(page.locator('video')).toBeVisible()
  await page.locator('video').evaluate(async(video:HTMLVideoElement)=>{video.muted=true;await video.play()})
  await expect.poll(()=>page.locator('video').evaluate((video:HTMLVideoElement)=>video.currentTime)).toBeGreaterThan(.5)
  await page.reload()
  await page.getByRole('button',{name:new RegExp(name)}).click()
  await expect(page.getByText('重新选择原视频',{exact:true})).toBeVisible()
  await page.getByLabel('重新选择原视频文件').setInputFiles(video)
  await expect(page.locator('video')).toBeVisible({timeout:90000})
  mkdirSync(resolve('../docs/evidence'),{recursive:true})
  writeFileSync(resolve('../docs/evidence/browser-local-import.json'),JSON.stringify({browser:'Microsoft Edge',
    source_sha256:source.sha256,input_bytes:source.size_bytes,duration_ms:source.duration_ms,
    uploaded_audio_bytes:chunks.reduce((n:number,c:{size_bytes:number})=>n+c.size_bytes,0),audio_chunks:chunks.length,
    video_upload:false,pause_resume:'passed',refresh_rebind:'passed',cloud_enabled:false},null,2))
})

test('offset PTS uses a relative audio range and a playable normalized preview',async({page})=>{
  await page.request.post('/api/v1/auth/login',{data:{username:'clipper-e2e',password:'isolated-e2e-password'}})
  await page.goto('/')
  await page.getByRole('button',{name:'导入录像',exact:true}).first().click()
  const name='时间归一测试 '+Date.now()
  await page.getByLabel('直播名称').fill(name)
  await page.getByLabel('原视频').setInputFiles(resolve('../.local/reference-media/pts-test.mp4'))
  await page.getByRole('button',{name:'连接并准备音频'}).click()
  await Promise.race([page.getByRole('dialog').waitFor({state:'hidden',timeout:30000}),
    page.getByRole('alert').waitFor({state:'visible',timeout:30000}).then(async()=>{throw Error(await page.getByRole('alert').innerText())})])
  const source=(await (await page.request.get('/api/v1/sources?q='+encodeURIComponent(name))).json()).items[0]
  expect(source.duration_ms).toBe(2112)
  await expect(page.locator('video')).toBeVisible({timeout:30000})
  await page.locator('video').evaluate(async(video:HTMLVideoElement)=>{video.muted=true;await video.play()})
  await expect.poll(()=>page.locator('video').evaluate((video:HTMLVideoElement)=>video.currentTime)).toBeGreaterThan(.5)
})
