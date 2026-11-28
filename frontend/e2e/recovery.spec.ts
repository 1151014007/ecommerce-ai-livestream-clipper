import {test,expect} from '@playwright/test'
import {resolve} from 'node:path'

for(const mode of ['uploaded','local'] as const){
  test('refresh resumes interrupted '+mode+' import with the same source and saved parts',async({page})=>{
    await page.request.post('/api/v1/auth/login',{data:{username:'clipper-e2e',password:'isolated-e2e-password'}})
    const name='恢复导入 '+mode+' '+Date.now(),file=resolve('../.local/reference-media/sj4000-authorized-75s.mp4')
    let interrupted=false,firstPartRequests=0
    await page.route(mode==='uploaded'?'**/api/v1/uploads/*/parts/*':'**/api/v1/sources/*/audio-chunks/*?*',async route=>{
      const index=Number(new URL(route.request().url()).pathname.split('/').at(-1))
      if(index===0)firstPartRequests++
      if(index===1&&!interrupted){interrupted=true;await route.abort('failed')}else await route.continue()
    })
    await page.goto('/lives');await page.getByRole('button',{name:'导入录像',exact:true}).first().click()
    if(mode==='uploaded')await page.getByRole('button',{name:'上传原片',exact:true}).click()
    await page.getByLabel('直播名称').fill(name);await page.getByLabel('原视频',{exact:true}).setInputFiles(file)
    await page.getByRole('button',{name:mode==='uploaded'?'上传并创建':'连接并准备音频',exact:true}).click()
    await expect(page.getByRole('alert')).toBeVisible({timeout:90000});expect(interrupted).toBe(true)
    const item=(await (await page.request.get('/api/v1/sources?q='+encodeURIComponent(name))).json()).items[0]
    await page.goto('/lives/'+item.id);await page.reload()
    await page.getByLabel(mode==='uploaded'?'继续上传原视频文件':'重新选择原视频文件',{exact:true}).setInputFiles(file)
    await expect.poll(async()=> (await (await page.request.get('/api/v1/sources/'+item.id)).json()).metadata.audio_verified,{timeout:90000}).toBe(true)
    const all=await (await page.request.get('/api/v1/sources?q='+encodeURIComponent(name))).json()
    expect(all.total).toBe(1);expect(all.items[0].id).toBe(item.id);expect(firstPartRequests).toBe(1)
  })
}
