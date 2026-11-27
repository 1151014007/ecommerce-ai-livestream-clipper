import {chromium} from '@playwright/test'
import {readFileSync,mkdirSync,writeFileSync} from 'node:fs'
import {resolve} from 'node:path'
const root=resolve('..'),base=process.env.CLIPPER_PREVIEW_URL||'http://127.0.0.1:18084'
if(!['127.0.0.1','localhost'].includes(new URL(base).hostname))throw Error('Capture only the local project preview')
function profile(path){return Object.fromEntries(readFileSync(path,'utf8').split(/\r?\n/).filter(line=>line.includes('=')&&!line.startsWith('#')).map(line=>{const i=line.indexOf('=');return [line.slice(0,i),line.slice(i+1).replace(/^(['"])(.*)\1$/,'$2')]}))}
const env=profile(resolve(root,'.env')),sample=JSON.parse(readFileSync(resolve(root,'.local/showcase/case.json'),'utf8'))
const output=resolve(root,'docs/screenshots');mkdirSync(output,{recursive:true})
const browser=await chromium.launch({channel:'msedge',headless:true})
const context=await browser.newContext({viewport:{width:1440,height:960},deviceScaleFactor:1,reducedMotion:'reduce'})
const page=await context.newPage(),saved=[]
async function screenshot(name){await page.evaluate(()=>document.fonts.ready);await page.screenshot({path:resolve(output,name)});saved.push(name)}
async function frame(ms){
  const player=page.locator('.player-region video').first()
  await player.waitFor({state:'visible'})
  await player.evaluate(async(video,target)=>Promise.race([
    (async()=>{
      video.muted=true;await video.play();video.pause()
      if(Math.abs(video.currentTime-target/1000)>.01){video.currentTime=target/1000;await new Promise(resolve=>video.addEventListener('seeked',resolve,{once:true}))}
      await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))
    })(),
    new Promise((_,reject)=>setTimeout(()=>reject(Error('Video frame did not become ready; state='+video.readyState)),15000))
  ]),ms)
}
try{
  const login=await context.request.post(base+'/api/v1/auth/login',{data:{username:env.BOOTSTRAP_ADMIN_USERNAME||'admin',password:env.BOOTSTRAP_ADMIN_PASSWORD}})
  if(!login.ok())throw Error('Preview login failed ('+login.status()+')')
  const source=await (await context.request.get(base+'/api/v1/sources/'+sample.source_id)).json()
  const transcript=await (await context.request.get(base+'/api/v1/sources/'+sample.source_id+'/transcript')).json()
  await page.goto(base+'/lives');await page.getByRole('button',{name:new RegExp(source.name.replace(/[.*+?^$()|[\]\\]/g,'\\$&'))}).waitFor()
  await screenshot('01-lives.png')
  await page.getByRole('button',{name:'导入录像',exact:true}).first().click()
  await page.getByLabel('直播名称').fill('SJ4000 · 新品讲解录像')
  await page.getByLabel('原视频').setInputFiles(resolve(root,'.local/reference-media/sj4000-authorized-75s.mp4'))
  await screenshot('02-import.png')
  await page.keyboard.press('Escape')
  await page.goto(base+'/lives/'+sample.source_id)
  await page.getByText('v'+transcript.number+' · '+transcript.segments.length+' 句',{exact:true}).waitFor()
  const camera=transcript.segments.find(s=>s.text.includes('Here we have the camera'))
  await page.getByRole('button',{name:'定位台词 '+camera.text,exact:true}).click()
  await frame(camera.start_ms+1800)
  await screenshot('03-workspace.png')
  await page.getByRole('button',{name:/原建议与人工复核/}).click()
  await screenshot('04-candidates.png')
  const box=transcript.segments.find(s=>s.text.includes('This is the box'))
  await page.getByRole('button',{name:'定位台词 '+box.text,exact:true}).click()
  await frame(box.start_ms+300)
  await page.goto(base+'/clips/'+sample.clips[0])
  await page.getByRole('dialog',{name:'编辑切片'}).waitFor()
  await frame(box.start_ms+300)
  await page.getByLabel('字幕 1 内容',{exact:true}).scrollIntoViewIfNeeded()
  await screenshot('05-clip-editor.png')
  await page.getByRole('button',{name:'预览真实帧封面',exact:true}).click()
  const image=page.getByRole('img',{name:'真实视频帧封面'});await image.waitFor({state:'visible',timeout:60000})
  await page.waitForFunction(()=>{const image=document.querySelector('.cover-picker img');return image&&image.complete&&image.naturalWidth>0})
  await page.locator('.cover-picker').scrollIntoViewIfNeeded()
  await screenshot('06-cover-copy.png')
  await page.goto(base+'/exports/'+sample.export_id)
  await page.getByRole('link',{name:'下载内容包',exact:true}).waitFor()
  await screenshot('07-package.png')
  await page.goto(base+'/lives/'+sample.source_id);await page.getByText('v'+transcript.number+' · '+transcript.segments.length+' 句',{exact:true}).waitFor()
  await frame(camera.start_ms+1800)
  await page.getByRole('button',{name:'任务',exact:true}).click()
  await page.getByText('自动建议未通过，候选已人工复核',{exact:true}).waitFor()
  await screenshot('08-task-records.png')
  writeFileSync(resolve(root,'docs/evidence/screenshots.json'),JSON.stringify({viewport:[1440,960],device_scale_factor:1,screenshots:saved,origin:'Actual local app, persistent licensed case, no mock routes or design images',new_model_calls:0},null,2))
  console.log('Captured '+saved.length+' actual application screens.')
}catch(error){await page.screenshot({path:resolve(root,'.local/capture-error.png')});throw error}
finally{await context.close();await browser.close()}
