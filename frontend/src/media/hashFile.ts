import { createSHA256 } from 'hash-wasm'

export async function hashStream(file:File,signal?:AbortSignal,progress?:(n:number)=>void) {
  const hash=await createSHA256();hash.init()
  for(let offset=0;offset<file.size;offset+=4*1024**2){
    signal?.throwIfAborted()
    hash.update(new Uint8Array(await file.slice(offset,offset+4*1024**2).arrayBuffer()))
    progress?.(Math.min(1,(offset+4*1024**2)/file.size))
  }
  signal?.throwIfAborted()
  return hash.digest('hex')
}

export function hashInWorker(file:File,signal:AbortSignal,progress?:(n:number)=>void) {
  signal.throwIfAborted()
  return new Promise<string>((resolve,reject)=>{
    const worker=new Worker(new URL('./hash.worker.ts',import.meta.url),{type:'module'})
    const clean=()=>{worker.terminate();signal.removeEventListener('abort',abort)}
    const abort=()=>{clean();reject(new DOMException('已停止处理','AbortError'))}
    signal.addEventListener('abort',abort,{once:true})
    worker.onmessage=event=>{
      if(signal.aborted)return
      if(typeof event.data.progress==='number')progress?.(event.data.progress)
      if(event.data.sha256){clean();resolve(event.data.sha256)}
      if(event.data.error){clean();reject(new Error('无法读取文件，请重新选择'))}
    }
    worker.onerror=()=>{clean();reject(new Error('文件校验进程未能启动，请刷新后重试'))}
    worker.postMessage({file})
  })
}
