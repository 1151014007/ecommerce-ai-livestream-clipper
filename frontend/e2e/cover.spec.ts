import {expect,test} from '@playwright/test'
import {resolve} from 'node:path'
import {readFileSync} from 'node:fs'
test('real-frame cover previews work locally and on server; edits invalidate old image and copy is previewed without submitting',async({page})=>{
  await page.request.post('/api/v1/auth/login',{data:{username:'clipper-e2e',password:'isolated-e2e-password'}})
  await page.goto('/')
  const csrf=(await page.context().cookies()).find(c=>c.name==='clipper_csrf')!.value,headers={'X-CSRF-Token':csrf}
  const name='真实封面校对 '+Date.now()
  await page.getByRole('button',{name:'导入录像',exact:true}).first().click();await page.getByRole('button',{name:'上传原片',exact:true}).click()
  await page.getByLabel('直播名称').fill(name);await page.getByLabel('原视频').setInputFiles(resolve('../.local/reference-media/sj4000-authorized-75s.mp4'))
  await page.getByRole('button',{name:'上传并创建'}).click();await page.getByRole('dialog').waitFor({state:'hidden',timeout:150000})
  const source=(await (await page.request.get('/api/v1/sources?q='+encodeURIComponent(name))).json()).items[0]
  const fixture=JSON.parse(readFileSync(resolve('../docs/fixtures/public-transcript.json'),'utf8'))
  const rows=fixture.segments.map((s:{id:string;start_ms:number;end_ms:number;text:string})=>({id:s.id,start_ms:s.start_ms,end_ms:s.end_ms,text:s.text}))
  const transcript=await (await page.request.put(`/api/v1/sources/${source.id}/transcript`,{headers,data:{expected_revision_id:null,segments:rows}})).json()
  const line=rows.find((s:{text:string})=>s.text.includes('This is the box'))
  const created=await page.request.post(`/api/v1/sources/${source.id}/clips`,{headers,data:{document:{source_id:source.id,transcript_revision_id:transcript.id,segment_ids:[line.id],title:'This is the box.',range:{start_ms:19160,end_ms:28000},cover_ms:20000,cover_text:'SJ4000 开箱',cues:[line]}}})
  expect(created.ok()).toBeTruthy();const clip=await created.json()
  await page.getByRole('button',{name:'直播',exact:true}).click();await page.getByRole('button',{name:new RegExp(name)}).click();await page.getByRole('button',{name:/This is the box.*v1/}).click()
  await page.getByRole('button',{name:'检查文案请求',exact:true}).click()
  const quote=page.getByRole('dialog',{name:'检查文案请求'})
  await expect(quote.getByText(/新增模型请求 1 次/)).toBeVisible()
  await page.getByRole('button',{name:'关闭文案检查'}).click()
  expect((await (await page.request.get(`/api/v1/jobs?source_id=${source.id}`)).json()).items).toHaveLength(0)
  await page.getByRole('button',{name:'预览真实帧封面'}).click()
  const image=page.getByRole('img',{name:'真实视频帧封面'})
  await expect(image).toBeVisible({timeout:60000});await expect.poll(()=>image.evaluate((e:HTMLImageElement)=>e.naturalWidth)).toBeGreaterThan(0)
  await page.getByLabel('封面取帧时间（秒）').fill('23');await page.getByLabel('封面文字',{exact:true}).fill('SJ4000 包装细节')
  await expect(image).toBeHidden();await page.getByRole('button',{name:'保存新版本'}).click();await expect(page.getByText('切片编辑 · v2')).toBeVisible()
  await page.reload();await page.getByRole('button',{name:new RegExp(name)}).click();await page.getByRole('button',{name:/This is the box.*v2/}).click()
  await page.getByRole('button',{name:'预览真实帧封面'}).click()
  await expect(image).toBeVisible({timeout:60000});await expect.poll(()=>image.evaluate((e:HTMLImageElement)=>e.naturalWidth)).toBeGreaterThan(0)
  const jobs=(await (await page.request.get(`/api/v1/jobs?source_id=${source.id}`)).json()).items
  expect(jobs).toHaveLength(1);expect(jobs[0].kind).toBe('cover');expect(jobs[0].state).toBe('succeeded')
  const outputs=(await (await page.request.get(`/api/v1/clips/${clip.id}/outputs?kind=cover`)).json()).items
  expect(outputs[0].current).toBe(true)
  await page.screenshot({path:resolve('../.local/e2e/cover-workspace.png')})
})
