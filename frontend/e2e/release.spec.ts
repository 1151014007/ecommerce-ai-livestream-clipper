import {test,expect} from '@playwright/test'
import {resolve} from 'node:path'
import {mkdirSync,readFileSync,writeFileSync} from 'node:fs'
import {createHash} from 'node:crypto'
import {execFileSync} from 'node:child_process'
import {unzipSync} from 'fflate'
test.use({baseURL:process.env.CLIPPER_RELEASE_BASE_URL||'http://127.0.0.1:18085'})
test.skip(!process.env.CLIPPER_RELEASE_BASE_URL,'Run explicitly against the isolated Docker release profile')
test('Docker serves isolated WASM, local encoding and a decoded persistent server package',async({page})=>{
  test.setTimeout(240000)
  const original=unzipSync(readFileSync(resolve('../examples/sj4000-reviewed-clips.zip')))
  const parent=JSON.parse(new TextDecoder().decode(original['manifest.json']))
  const first=parent.completed[0],entry=first.files.find((f:{path:string})=>f.path.endsWith('/video.mp4'))
  const folder=resolve('../.local/release-inputs');mkdirSync(folder,{recursive:true})
  const file=resolve(folder,'sj4000-authorized-excerpt.mp4');writeFileSync(file,original[entry.path])
  const login=await page.request.post('/api/v1/auth/login',{data:{
    username:process.env.CLIPPER_E2E_USERNAME||'admin',password:process.env.CLIPPER_E2E_PASSWORD}})
  expect(login.ok()).toBeTruthy()
  await page.goto('/lives');expect(await page.evaluate(()=>crossOriginIsolated)).toBe(true)
  const headers={'X-CSRF-Token':(await page.context().cookies()).find(c=>c.name==='clipper_csrf')!.value}
  async function importFile(name:string,uploaded:boolean){
    await page.getByRole('button',{name:'导入录像',exact:true}).first().click()
    if(uploaded)await page.getByRole('button',{name:'上传原片',exact:true}).click()
    await page.getByLabel('直播名称').fill(name);await page.getByLabel('原视频').setInputFiles(file)
    await page.getByRole('button',{name:uploaded?'上传并创建':'连接并准备音频',exact:true}).click()
    await page.getByRole('dialog').waitFor({state:'hidden',timeout:120000})
    return (await (await page.request.get('/api/v1/sources?q='+encodeURIComponent(name))).json()).items[0]
  }
  const source=await importFile('SJ4000 · 容器原生成片 '+Date.now(),true)
  await page.getByRole('button',{name:'手动选段',exact:true}).click()
  await page.getByLabel('切片标题',{exact:true}).fill('SJ4000 · 商品包装实拍')
  await page.getByLabel('开始时间（秒）').fill('0.2');await page.getByLabel('结束时间（秒）').fill('3.5')
  await page.getByLabel('画面比例').selectOption('9:16')
  await page.getByRole('button',{name:'添加字幕',exact:true}).click()
  await page.getByLabel('字幕 1 内容',{exact:true}).fill('商品包装实拍\n使用原始画面')
  await page.getByLabel('字幕烧录到画面',{exact:true}).check()
  await page.getByLabel('封面文字',{exact:true}).fill('SJ4000 包装细节')
  await page.getByRole('button',{name:'保存新版本'}).click()
  await expect(page.getByText('切片编辑 · v2')).toBeVisible()
  await page.getByRole('button',{name:'渲染当前版本',exact:true}).click()
  await expect(page.locator('.render-result video')).toBeVisible({timeout:90000})
  await page.getByRole('button',{name:'核对或修改使用权资料'}).click()
  await page.getByLabel('使用权状态').selectOption('license_checked')
  await page.getByLabel('作者',{exact:true}).fill('Devidutta sahoo')
  await page.getByLabel('公开来源地址').fill('https://commons.wikimedia.org/wiki/File:SJ4000_unboxing.webm')
  await page.getByLabel('许可名称').fill('CC BY 3.0')
  await page.getByRole('button',{name:'保存使用权资料'}).click()
  await expect(page.getByLabel('我已核对录像使用权及来源信息')).toBeEnabled()
  await page.getByLabel('我已检查本版本的画面、字幕、文案和商品归属').check()
  await page.getByLabel('我已核对录像使用权及来源信息').check()
  await page.getByRole('button',{name:'确认当前版本',exact:true}).click()
  await expect(page.getByText('此版本已确认',{exact:true})).toBeVisible()
  await page.getByRole('button',{name:'生成交付包（1）',exact:true}).click()
  const link=page.getByRole('link',{name:'下载已审核内容包'})
  await expect(link).toBeVisible({timeout:60000})
  const exportId=(await link.getAttribute('href'))!.split('/').at(-2)!
  const exported=await (await page.request.get('/api/v1/exports/'+exportId)).json()
  const response=await page.request.get('/api/v1/exports/'+exportId+'/file')
  const downloaded=await response.body()
  expect(createHash('sha256').update(downloaded).digest('hex')).toBe(exported.sha256)
  const nativeFiles=unzipSync(downloaded),nativeManifest=JSON.parse(new TextDecoder().decode(nativeFiles['manifest.json']))
  for(const item of nativeManifest.completed)for(const fact of item.files){
    expect(createHash('sha256').update(nativeFiles[fact.path]).digest('hex')).toBe(fact.sha256)
    if(fact.path.endsWith('/video.mp4')){
      const nativePath=resolve(folder,'native-video.mp4');writeFileSync(nativePath,nativeFiles[fact.path])
      execFileSync(process.env.CLIPPER_FFMPEG_BIN||'ffmpeg',['-v','error','-xerror','-i',nativePath,'-f','null','-'])
    }
  }
  expect((await page.request.get('/api/v1/exports/'+exportId+'/file',{headers:{Range:'bytes=0-31'}})).status()).toBe(206)
  writeFileSync(resolve('../.local/release-case.json'),JSON.stringify({source_id:source.id,export_id:exportId,sha256:exported.sha256}))
  await page.getByRole('button',{name:'关闭切片编辑'}).click()
  await importFile('SJ4000 · 容器本机成片 '+Date.now(),false)
  await page.getByRole('button',{name:'手动选段',exact:true}).click()
  await page.getByRole('button',{name:'本机导出',exact:true}).click()
  await page.getByLabel('保存方式').selectOption('blob')
  await page.getByRole('button',{name:'生成内容包',exact:true}).click()
  const local=page.getByRole('link',{name:'下载 ZIP',exact:true});await expect(local).toBeVisible({timeout:90000})
  const downloadPromise=page.waitForEvent('download');await local.click()
  const download=await downloadPromise;await download.saveAs(resolve(folder,'browser-content.zip'))
  const localFiles=unzipSync(readFileSync(resolve(folder,'browser-content.zip')))
  const manifest=JSON.parse(new TextDecoder().decode(localFiles['manifest.json']))
  expect(manifest.approved).toBe(false);expect(manifest.verification).toBe('client_reported')
  const allJobs=(await (await page.request.get('/api/v1/jobs?source_id='+source.id)).json()).items
  expect(allJobs.every((job:{kind:string})=>!['transcribe','analyze','copy'].includes(job.kind))).toBe(true)
  writeFileSync(resolve('../docs/evidence/docker-browser.json'),JSON.stringify({
    isolation_headers:'passed',native_package_hash:exported.sha256,native_video_decode:'server and independent host decode passed',
    native_range:'passed',browser_wasm_encode:'passed',browser_package_approved:false,new_model_calls:0,
    note:'Real licensed product excerpt from the checked-in example package; no synthetic showcase footage.'
  },null,2))
  // Keep the normal CSRF boundary exercised on the real container server.
  expect((await page.request.post('/api/v1/exports/quote',{headers,data:{approval_ids:[]}})).status()).toBe(422)
})
