import {expect,test} from '@playwright/test'
import {resolve} from 'node:path'
import {mkdirSync,readFileSync,writeFileSync} from 'node:fs'
import {createHash} from 'node:crypto'
import {execFileSync} from 'node:child_process'
import {unzipSync} from 'fflate'
test('actual local WASM export downloads a decoded, hashed video with subtitles and a client-only receipt',async({page})=>{
  await page.request.post('/api/v1/auth/login',{data:{username:'clipper-e2e',password:'isolated-e2e-password'}})
  await page.goto('/')
  const csrf=(await page.context().cookies()).find(c=>c.name==='clipper_csrf')!.value
  await page.getByRole('button',{name:'导入录像',exact:true}).first().click()
  const name='本机精确成片 '+Date.now()
  await page.getByLabel('直播名称').fill(name)
  await page.getByLabel('原视频').setInputFiles(resolve('../.local/reference-media/sj4000-authorized-75s.mp4'))
  await page.getByRole('button',{name:'连接并准备音频'}).click()
  await page.getByRole('dialog').waitFor({state:'hidden',timeout:150000})
  const source=(await (await page.request.get('/api/v1/sources?q='+encodeURIComponent(name))).json()).items[0]
  const doc={source_id:source.id,title:'This is the box.',range:{start_ms:19160,end_ms:25000},ratio:'9:16',crop_center:{x:.55,y:.5},cover_ms:20000,cover_text:'SJ4000 真实开箱',cues:[{id:'a',start_ms:19160,end_ms:20360,text:'This is the box.\r\n包装展示'}]}
  const clipResponse=await page.request.post(`/api/v1/sources/${source.id}/clips`,{headers:{'X-CSRF-Token':csrf},data:{document:doc}})
  expect(clipResponse.ok()).toBeTruthy();const clip=await clipResponse.json()
  await page.getByRole('button',{name:'直播',exact:true}).click();await page.getByRole('button',{name:new RegExp(name)}).click()
  await page.getByRole('button',{name:/This is the box.*v1/}).click()
  await page.getByRole('button',{name:'本机导出',exact:true}).click()
  await page.getByLabel('保存方式').selectOption('blob')
  const start=Date.now()
  await page.getByRole('button',{name:'生成内容包'}).click()
  await expect(page.getByText('正在精确编码…',{exact:true})).toBeVisible({timeout:60000})
  await page.getByRole('button',{name:'停止本机导出'}).click()
  await expect(page.getByRole('alert')).toContainText('已停止本机导出')
  await page.getByRole('button',{name:'生成内容包'}).click()
  const link=page.getByRole('link',{name:'下载 ZIP'})
  await expect(link).toBeVisible({timeout:150000})
  const downloadPromise=page.waitForEvent('download');await link.click();const download=await downloadPromise
  const dir=resolve('../.local/e2e/local-output');mkdirSync(dir,{recursive:true})
  await download.saveAs(resolve(dir,'content.zip'))
  const zip=readFileSync(resolve(dir,'content.zip')),files=unzipSync(zip)
  const manifest=JSON.parse(new TextDecoder().decode(files['manifest.json']))
  expect(manifest.verification).toBe('client_reported');expect(manifest.failed).toHaveLength(0)
  const item=manifest.completed[0];expect(item.receipt_recorded).toBe(true)
  for(const [name,entry] of Object.entries(item.files) as [string,{sha256:string;size_bytes:number}][]){const bytes=files[item.directory+'/'+name];expect(bytes.byteLength).toBe(entry.size_bytes);expect(createHash('sha256').update(bytes).digest('hex')).toBe(entry.sha256)}
  const mp4=resolve(dir,'video.mp4');writeFileSync(mp4,files[item.directory+'/video.mp4'])
  const ffprobe=process.env.CLIPPER_FFPROBE_BIN||'ffprobe',ffmpeg=process.env.CLIPPER_FFMPEG_BIN||'ffmpeg'
  const info=JSON.parse(execFileSync(ffprobe,['-v','error','-show_format','-show_streams','-of','json',mp4],{encoding:'utf8'}))
  const video=info.streams.find((s:{codec_type:string})=>s.codec_type==='video')
  expect(video.width).toBe(396);expect(video.height).toBe(704);expect(Math.abs(Number(info.format.duration)-5.84)).toBeLessThanOrEqual(.05)
  execFileSync(ffmpeg,['-v','error','-xerror','-i',mp4,'-f','null','-'])
  expect(new TextDecoder().decode(files[item.directory+'/subtitles.srt'])).toContain('00:00:00,000 --> 00:00:01,200')
  const receipts=(await (await page.request.get(`/api/v1/clips/${clip.id}/local-receipts`)).json()).items
  expect(receipts).toHaveLength(1);expect(receipts[0].verification).toBe('client_reported')
  const jobs=(await (await page.request.get(`/api/v1/jobs?source_id=${source.id}`)).json()).items
  expect(jobs).toHaveLength(0)
  const memory=await page.evaluate(()=>{const p=performance as Performance&{memory?:{usedJSHeapSize:number}};return p.memory?.usedJSHeapSize??null})
  writeFileSync(resolve('../docs/evidence/browser-local-render.json'),JSON.stringify({browser:'Microsoft Edge',source_sha256:source.sha256,range_ms:[19160,25000],output_bytes:files[item.directory+'/video.mp4'].byteLength,archive_bytes:zip.byteLength,duration_ms:Math.round(Number(info.format.duration)*1000),width:video.width,height:video.height,elapsed_ms:Date.now()-start,js_main_thread_heap_bytes:memory,memory_note:'浏览器 JS 主线程快照，未覆盖 WASM worker 与浏览器进程总内存；不作为全量峰值声明。',verification:'client_reported',independent_native_decode:'passed',new_model_calls:0},null,2))
})

test('fast copy is explicitly approximate and keeps a client reported receipt',async({page})=>{
  await page.request.post('/api/v1/auth/login',{data:{username:'clipper-e2e',password:'isolated-e2e-password'}})
  await page.goto('/')
  const csrf=(await page.context().cookies()).find(c=>c.name==='clipper_csrf')!.value
  const name='快速复制回归 '+Date.now()
  await page.getByRole('button',{name:'导入录像',exact:true}).first().click()
  await page.getByLabel('直播名称').fill(name);await page.getByLabel('原视频').setInputFiles(resolve('../.local/reference-media/pts-test.mp4'))
  await page.getByRole('button',{name:'连接并准备音频'}).click();await page.getByRole('dialog').waitFor({state:'hidden',timeout:60000})
  const source=(await (await page.request.get('/api/v1/sources?q='+encodeURIComponent(name))).json()).items[0]
  const response=await page.request.post(`/api/v1/sources/${source.id}/clips`,{headers:{'X-CSRF-Token':csrf},data:{document:{source_id:source.id,title:'快速复制测试',range:{start_ms:0,end_ms:1000},cover_ms:500,burn_subtitles:false}}})
  expect(response.ok()).toBeTruthy();const clip=await response.json()
  await page.getByRole('button',{name:'直播',exact:true}).click();await page.getByRole('button',{name:new RegExp(name)}).click()
  await page.getByRole('button',{name:/快速复制测试.*v1/}).click();await page.getByRole('button',{name:'本机导出',exact:true}).click()
  await page.getByLabel('保存方式').selectOption('blob');await page.getByLabel('编码方式').selectOption('fast')
  await expect(page.getByText('快速复制，切点受关键帧影响，可能提前或偏移',{exact:true})).toBeVisible()
  await page.getByRole('button',{name:'生成内容包'}).click();await expect(page.getByRole('link',{name:'下载 ZIP'})).toBeVisible({timeout:60000})
  const receipts=(await (await page.request.get(`/api/v1/clips/${clip.id}/local-receipts`)).json()).items
  expect(receipts[0].encoding).toBe('fast_copy');expect(receipts[0].verification).toBe('client_reported')
})
