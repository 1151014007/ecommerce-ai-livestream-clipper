import {expect,test} from '@playwright/test'
import {resolve} from 'node:path'
import {mkdirSync,readFileSync,writeFileSync} from 'node:fs'
import {createHash} from 'node:crypto'
import {execFileSync} from 'node:child_process'
import {unzipSync} from 'fflate'
test('two real product clips are rendered, rights-reviewed, approved and downloaded with verified package hashes',async({page})=>{
  await page.request.post('/api/v1/auth/login',{data:{username:'clipper-e2e',password:'isolated-e2e-password'}})
  await page.goto('/')
  const csrf=(await page.context().cookies()).find(c=>c.name==='clipper_csrf')!.value,headers={'X-CSRF-Token':csrf}
  const name='SJ4000 授权开箱交付 '+Date.now()
  await page.getByRole('button',{name:'导入录像',exact:true}).first().click();await page.getByRole('button',{name:'上传原片',exact:true}).click()
  await page.getByLabel('直播名称').fill(name);await page.getByLabel('原视频').setInputFiles(resolve('../.local/reference-media/sj4000-authorized-75s.mp4'))
  await page.getByRole('button',{name:'上传并创建'}).click();await page.getByRole('dialog').waitFor({state:'hidden',timeout:150000})
  const source=(await (await page.request.get('/api/v1/sources?q='+encodeURIComponent(name))).json()).items[0]
  const fixture=JSON.parse(readFileSync(resolve('../docs/fixtures/public-transcript.json'),'utf8'))
  type Line={id:string;start_ms:number;end_ms:number;text:string}
  const rows:Line[]=fixture.segments.map((s:Line)=>({id:s.id,start_ms:s.start_ms,end_ms:s.end_ms,text:s.text}))
  const transcript=await (await page.request.put('/api/v1/sources/'+source.id+'/transcript',{headers,data:{expected_revision_id:null,segments:rows}})).json()
  const recipes=[{title:'SJ4000 · 包装细节',start:19160,end:25000,ratio:'3:4'},{title:'SJ4000 · 拆封与机身',start:38750,end:53500,ratio:'9:16'}]
  for(const recipe of recipes){
    const lines=rows.filter(s=>s.start_ms<recipe.end&&s.end_ms>recipe.start)
    const result=await page.request.post('/api/v1/sources/'+source.id+'/clips',{headers,data:{document:{source_id:source.id,transcript_revision_id:transcript.id,segment_ids:lines.map(s=>s.id),title:recipe.title,range:{start_ms:recipe.start,end_ms:recipe.end},ratio:recipe.ratio,crop_center:{x:.55,y:.5},cover_ms:recipe.start+300,cover_text:recipe.title,copy:'查看 SJ4000 的真实开箱过程，保留原始画面与讲解。',cues:lines}}})
    expect(result.ok()).toBeTruthy()
  }
  await page.getByRole('button',{name:'直播',exact:true}).click();await page.getByRole('button',{name:new RegExp(name)}).click()
  for(let i=0;i<recipes.length;i++){
    await page.getByRole('button',{name:new RegExp(recipes[i].title+'.*v1')}).click()
    await page.getByRole('button',{name:'渲染当前版本'}).click()
    const review=page.locator('.export-review')
    await expect(review.getByText('服务器已解码核验',{exact:true})).toBeVisible({timeout:90000})
    if(i===0){
      await page.getByRole('button',{name:'核对或修改使用权资料'}).click()
      await page.getByLabel('使用权状态').selectOption('license_checked')
      await page.getByLabel('作者',{exact:true}).fill(fixture.author)
      await page.getByLabel('公开来源地址').fill(fixture.source)
      await page.getByLabel('许可名称').fill(fixture.license)
      await page.getByLabel('公开来源说明').fill('原视频 00:15–01:30 的授权摘录；保留作者与许可，不代表品牌背书。')
      await page.getByRole('button',{name:'保存使用权资料'}).click()
      await expect(review.getByText('许可：'+fixture.license)).toBeVisible()
    }
    await page.getByLabel('我已检查本版本的画面、字幕、文案和商品归属').check()
    await page.getByLabel('我已核对录像使用权及来源信息').check()
    await page.getByRole('button',{name:'确认当前版本',exact:true}).click()
    await expect(review.getByText('此版本已确认',{exact:true})).toBeVisible()
    if(i===0)await page.getByRole('button',{name:'关闭切片编辑'}).click()
  }
  await page.getByLabel('加入交付包 '+recipes[0].title).check()
  await page.getByRole('button',{name:'生成交付包（2）'}).click()
  const link=page.getByRole('link',{name:'下载已审核内容包'})
  await expect(link).toBeVisible({timeout:60000})
  const waiting=page.waitForEvent('download');await link.click();const download=await waiting
  const directory=resolve('../.local/e2e/delivery');mkdirSync(directory,{recursive:true})
  await download.saveAs(resolve(directory,'content.zip'))
  const bytes=readFileSync(resolve(directory,'content.zip')),files=unzipSync(bytes),manifest=JSON.parse(new TextDecoder().decode(files['manifest.json']))
  expect(manifest.completed).toHaveLength(2);expect(manifest.failed).toHaveLength(0)
  for(const item of manifest.completed){
    expect(item.verification).toBe('server_decoded');expect(item.source_rights.author).toBe(fixture.author);expect(item.source_rights.license).toBe(fixture.license)
    for(const entry of item.files){
      const data=files[entry.path];expect(createHash('sha256').update(data).digest('hex')).toBe(entry.sha256);expect(data.byteLength).toBe(entry.size_bytes)
      if(entry.path.endsWith('/video.mp4')){
        const path=resolve(directory,item.clip_id+'.mp4');writeFileSync(path,data)
        execFileSync(process.env.CLIPPER_FFMPEG_BIN||'ffmpeg',['-v','error','-xerror','-i',path,'-f','null','-'])
      }
    }
  }
  const exports=(await (await page.request.get('/api/v1/exports')).json()).items
  const record=exports.find((e:{sha256:string})=>e.sha256===createHash('sha256').update(bytes).digest('hex'))
  expect(record).toBeTruthy()
  const refused=await page.request.post('/api/v1/exports/'+record.id+'/deliveries',{headers,data:{target:'material_center',request_id:crypto.randomUUID()}})
  expect(refused.status()).toBe(409)
  await page.screenshot({path:resolve('../.local/e2e/final-package.png')})
  writeFileSync(resolve('../docs/evidence/final-package.json'),JSON.stringify({source_sha256:source.sha256,clips:manifest.completed.map((c:{title:string;source_range:unknown;verification:string;files:unknown})=>({title:c.title,range:c.source_range,verification:c.verification,files:c.files})),size_bytes:bytes.byteLength,sha256:record.sha256,independent_decode:'passed',all_file_hashes:'passed',delivery:'not_configured',new_model_calls:0},null,2))
})
