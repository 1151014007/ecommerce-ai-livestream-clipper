import { expect,it,vi } from 'vitest'
const state=vi.hoisted(()=>({autoLoad:false,workers:0,peak:0}))
vi.mock('@ffmpeg/ffmpeg',()=>({FFFSType:{WORKERFS:'WORKERFS'},FFmpeg:class{
  loaded=false;reject:(reason:Error)=>void=()=>{};alive=true
  constructor(){state.workers++;state.peak=Math.max(state.peak,state.workers)}
  load(){if(state.autoLoad){this.loaded=true;return Promise.resolve(true)}return new Promise((_resolve,reject)=>{this.reject=reject})}
  async createDir(){}async mount(){}async unmount(){}
  terminate(){if(this.alive){this.alive=false;state.workers--;this.reject(new Error('terminated'))}}
}}))
import { withVideo,mediaBusy,subscribeMedia } from './ffmpegRuntime'

it('can restart immediately after cancelling initialization without overlapping workers',async()=>{
  const first=new AbortController()
  const pending=withVideo({name:'file.mp4'} as File,first.signal,async()=>0).catch(()=>-1)
  first.abort()
  state.autoLoad=true
  const next=withVideo({name:'file.mp4'} as File,new AbortController().signal,async()=>42)
  await expect(next).resolves.toBe(42)
  expect(await pending).toBe(-1)
  expect(state.peak).toBe(1);expect(state.workers).toBe(0)
})
it('publishes busy state so export waits for compatibility preview instead of failing a clip',async()=>{
  expect(mediaBusy()).toBe(false);state.autoLoad=false
  const changes:boolean[]=[],stop=subscribeMedia(()=>changes.push(mediaBusy()))
  const controller=new AbortController(),pending=withVideo({name:'file.mp4'} as File,controller.signal,async()=>0).catch(()=>-1)
  expect(mediaBusy()).toBe(true);controller.abort();await pending
  expect(mediaBusy()).toBe(false);expect(changes).toEqual([true,false]);stop()
})
