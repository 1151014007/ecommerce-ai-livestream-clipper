import { hashInWorker } from './hashFile'
import { probeLocalVideo } from './ffmpegRuntime'
import type { VideoMetadata } from './ffmpegRuntime'

export type Fingerprint={sha256:string;size:number;name:string}
export type LocalHandle={getFile:()=>Promise<File>;queryPermission?:(options:{mode:'read'})=>Promise<PermissionState>;requestPermission?:()=>Promise<PermissionState>}
type PickerWindow=Window & {showOpenFilePicker?: (options:{multiple:boolean;types:{description:string;accept:Record<string,string[]>}[]})=>Promise<LocalHandle[]>}
export function supportsFileHandle(){return typeof (window as PickerWindow).showOpenFilePicker==='function'}
export async function pickLocalFile(){
  const picker=(window as PickerWindow).showOpenFilePicker
  if(!picker)throw new Error('此浏览器需要使用文件选择框')
  const [handle]=await picker.call(window,{multiple:false,types:[{description:'视频录像',accept:{'video/*':['.mp4','.mov','.mkv','.webm']}}]})
  return {file:await handle.getFile(),handle}
}
export type BindingRecord={fingerprint:Fingerprint;handle?:LocalHandle}
export type LocalSourceBinding={file:File;fingerprint:Fingerprint;metadata:VideoMetadata;url:string;handle?:LocalHandle;preview?:{url:string;start_ms:number;end_ms:number};dispose:()=>void}
const bindings=new Map<string,LocalSourceBinding>()

export async function ensureSameFile(file:File,expected:Fingerprint,signal:AbortSignal,hash=hashInWorker) {
  if(file.size!==expected.size||await hash(file,signal)!==expected.sha256)throw new Error('所选文件与原视频内容不一致，请选择原文件')
}

export async function bindSource(file:File,signal:AbortSignal,handle?:LocalHandle,expected?:Fingerprint):Promise<LocalSourceBinding> {
  if(file.size<=0||file.size>8*1024**3)throw new Error('本机视频大小需在 8 GiB 以内')
  const sha256=await hashInWorker(file,signal)
  if(expected&&(file.size!==expected.size||sha256!==expected.sha256))throw new Error('所选文件与原视频内容不一致，请选择原文件')
  const metadata=await probeLocalVideo(file,signal)
  signal.throwIfAborted()
  const url=URL.createObjectURL(file)
  const binding:LocalSourceBinding={file,fingerprint:{sha256,size:file.size,name:file.name},metadata,url,handle,
    dispose:()=>{URL.revokeObjectURL(url);if(binding.preview)URL.revokeObjectURL(binding.preview.url)}}
  return binding
}

export async function restoreBinding(record:BindingRecord) {
  if(!record.handle)return {state:'needs_local_file' as const}
  try{
    if(record.handle.queryPermission&&await record.handle.queryPermission({mode:'read'})!=='granted')return {state:'needs_local_file' as const}
    return {state:'available' as const,file:await record.handle.getFile(),handle:record.handle}
  }catch{return {state:'needs_local_file' as const}}
}

export function rememberBinding(id:string,binding:LocalSourceBinding) {if(bindings.get(id)!==binding)bindings.get(id)?.dispose();bindings.set(id,binding)}
export function currentBinding(id:string) {return bindings.get(id)}
export function releaseBindings(){bindings.forEach(v=>v.dispose());bindings.clear()}

async function db() {
  return new Promise<IDBDatabase>((resolve,reject)=>{const request=indexedDB.open('clip-studio-file-bindings',1)
    request.onupgradeneeded=()=>request.result.createObjectStore('bindings')
    request.onsuccess=()=>resolve(request.result);request.onerror=()=>reject(request.error)})
}
export async function persistBinding(id:string,binding:LocalSourceBinding) {
  const database=await db()
  try{await new Promise<void>((resolve,reject)=>{const tx=database.transaction('bindings','readwrite')
    tx.objectStore('bindings').put({fingerprint:binding.fingerprint,handle:binding.handle},id)
    tx.oncomplete=()=>resolve();tx.onerror=()=>reject(tx.error)})}finally{database.close()}
}
export async function savedBinding(id:string):Promise<BindingRecord|null> {
  const database=await db()
  try{return await new Promise((resolve,reject)=>{const req=database.transaction('bindings').objectStore('bindings').get(id)
    req.onsuccess=()=>resolve(req.result||null);req.onerror=()=>reject(req.error)})}finally{database.close()}
}
