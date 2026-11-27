import {expect,test} from '@playwright/test'
import {resolve} from 'node:path'
test('uploaded real footage renders in the workspace and offset source gets a private bounded proxy',async({page})=>{
  await page.request.post('/api/v1/auth/login',{data:{username:'clipper-e2e',password:'isolated-e2e-password'}})
  await page.goto('/')
  const csrf=(await page.context().cookies()).find(c=>c.name==='clipper_csrf')!.value
  async function importVideo(name:string,path:string){
    await page.getByRole('button',{name:'导入录像',exact:true}).first().click()
    await page.getByRole('button',{name:'上传原片',exact:true}).click()
    await page.getByLabel('直播名称').fill(name);await page.getByLabel('原视频').setInputFiles(path)
    await page.getByLabel('我拥有此录像，或已取得使用授权').check()
    await page.getByRole('button',{name:'上传并创建'}).click()
    await page.getByRole('dialog').waitFor({state:'hidden',timeout:150000})
    return (await (await page.request.get('/api/v1/sources?q='+encodeURIComponent(name))).json()).items[0]
  }
  const name='真实开箱成片 '+Date.now()
  const source=await importVideo(name,resolve('../.local/reference-media/sj4000-authorized-75s.mp4'))
  const response=await page.request.post(`/api/v1/sources/${source.id}/clips`,{headers:{'X-CSRF-Token':csrf},data:{document:{source_id:source.id,
    title:'This is the box.',range:{start_ms:19160,end_ms:28000},ratio:'3:4',crop_center:{x:.55,y:.5},cover_ms:20000,
    cover_text:'SJ4000 开箱',cues:[{id:'a',start_ms:19160,end_ms:20360,text:'This is the box.'}]}}})
  expect(response.ok()).toBeTruthy();const clip=await response.json()
  await page.getByRole('button',{name:'直播',exact:true}).click();await page.getByRole('button',{name:new RegExp(name)}).click()
  await page.getByRole('button',{name:/This is the box.*v1/}).click()
  await expect.poll(async()=> (await page.getByLabel('封面取帧时间（秒）').boundingBox())!.width).toBeGreaterThan(300)
  await page.getByRole('button',{name:'渲染当前版本'}).click()
  await expect(page.getByText(/服务器已解码核验/)).toBeVisible({timeout:90000})
  await expect(page.locator('.render-result video')).toBeVisible()
  const current=await (await page.request.get(`/api/v1/clips/${clip.id}`)).json()
  expect(current.active_render_id).toBeTruthy()
  const artifact=await (await page.request.get(`/api/v1/artifacts/${current.active_render_id}`)).json()
  expect(artifact.media.width).toBe(540);expect(artifact.media.height).toBe(720)
  expect(artifact.verification).toBe('server_decoded')
  const range=await page.request.get(`/api/v1/artifacts/${artifact.id}/files/video.mp4`,{headers:{Range:'bytes=0-15'}})
  expect(range.status()).toBe(206)
  await page.screenshot({path:resolve('../.local/e2e/server-render.png')})
  await page.getByRole('button',{name:'关闭切片编辑'}).click()
  const offset='偏移录像兼容预览 '+Date.now()
  await importVideo(offset,resolve('../.local/reference-media/pts-test.mp4'))
  await page.reload();await page.getByRole('button',{name:new RegExp(offset)}).click()
  await page.getByRole('button',{name:'准备兼容预览'}).click()
  await expect(page.locator('.server-preview video')).toBeVisible({timeout:60000})
  await page.locator('.server-preview video').evaluate(async(v:HTMLVideoElement)=>{v.muted=true;await v.play()})
  await expect.poll(()=>page.locator('.server-preview video').evaluate((v:HTMLVideoElement)=>v.currentTime)).toBeGreaterThan(.5)
})
