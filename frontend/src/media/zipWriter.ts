import {Zip,ZipPassThrough} from 'fflate'
export const MAX_ARCHIVE_BYTES=250*1024**2,MAX_BLOB_BYTES=64*1024**2
export interface ArchiveSink{write:(data:Uint8Array)=>Promise<void>;close:()=>Promise<void>;abort:()=>Promise<void>}
export class ByteLimit{
  bytes=0
  constructor(public limit:number){}
  add(bytes:number){if(!Number.isSafeInteger(bytes)||bytes<0||this.bytes+bytes>this.limit)throw new Error('文件大小超出当前下载方式限制');this.bytes+=bytes}
}
export class BlobSink implements ArchiveSink{
  private chunks:Uint8Array<ArrayBuffer>[]=[]
  private budget:ByteLimit
  private stopped=false
  constructor(limit=MAX_BLOB_BYTES){this.budget=new ByteLimit(limit)}
  async write(data:Uint8Array){if(this.stopped)throw new Error('下载已关闭');this.budget.add(data.byteLength);this.chunks.push(data as Uint8Array<ArrayBuffer>)}
  async close(){this.stopped=true}
  async abort(){this.stopped=true;this.chunks=[]}
  blob(){if(!this.stopped)throw new Error('压缩包尚未完成');return new Blob(this.chunks,{type:'application/zip'})}
}
export class ArchiveWriter{
  private zip:Zip
  private pending:Promise<void>=Promise.resolve()
  private failure:unknown
  private budget:ByteLimit
  private ended=false
  private paths=new Set<string>()
  constructor(private sink:ArchiveSink,limit=MAX_ARCHIVE_BYTES){
    this.budget=new ByteLimit(limit)
    this.zip=new Zip((error,data)=>{
      if(error){this.failure=error;return}
      try{this.budget.add(data.byteLength)}catch(e){this.failure=e;return}
      this.pending=this.pending.then(()=>this.sink.write(data))
      // Attach a rejection handler immediately; flush still propagates the error.
      void this.pending.catch(e=>{this.failure=e})
    })
  }
  get bytes(){return this.budget.bytes}
  private async flush(){await this.pending;if(this.failure)throw this.failure}
  async add(path:string,data:Uint8Array|Blob,signal:AbortSignal){
    if(this.ended)throw new Error('压缩包已关闭')
    if(!path||path.startsWith('/')||path.includes('\\')||path.includes('\0')||path.split('/').some(p=>!p||p==='.'||p==='..')||/^[a-z]:/i.test(path)||this.paths.has(path)||this.paths.size>=100)throw new Error('压缩包路径无效或重复')
    signal.throwIfAborted();this.paths.add(path)
    const size=data instanceof Blob?data.size:data.byteLength
    if(size+this.bytes>this.budget.limit)throw new Error('文件大小超出压缩包限制')
    const file=new ZipPassThrough(path);file.mtime=new Date('1980-01-01T00:00:00Z');this.zip.add(file);await this.flush()
    for(let offset=0;offset<size;offset+=1024**2){signal.throwIfAborted();const end=Math.min(size,offset+1024**2);const chunk=data instanceof Blob?new Uint8Array(await data.slice(offset,end).arrayBuffer()):data.subarray(offset,end);file.push(chunk,end===size);await this.flush()}
    if(!size){file.push(new Uint8Array(),true);await this.flush()}
  }
  async finish(){if(this.ended)throw new Error('压缩包已关闭');this.ended=true;try{this.zip.end();await this.flush();await this.sink.close()}catch(e){await this.sink.abort();throw e}}
  async abort(){if(!this.ended){this.ended=true;this.zip.terminate()}await this.pending.catch(()=>{});await this.sink.abort()}
}
