import { useEffect, useRef, useState } from 'react'
import { FileVideo, X } from 'lucide-react'
import { post } from '../../lib/http'
import { uploadFile } from './api'
import type { Source } from './api'

export default function SourceImport({onImported,onClose}:{onImported:(s:Source)=>void;onClose:()=>void}) {
  const [name,setName]=useState(''), [file,setFile]=useState<File|null>(null), [rights,setRights]=useState(false)
  const [busy,setBusy]=useState(false), [status,setStatus]=useState(''), [error,setError]=useState('')
  const pending=useRef<Source|null>(null), controller=useRef<AbortController|null>(null), input=useRef<HTMLInputElement>(null)
  useEffect(()=> { const old=document.activeElement as HTMLElement; input.current?.focus(); return()=>{controller.current?.abort();old?.focus()} },[])
  async function submit(e:React.FormEvent) {
    e.preventDefault(); if (!file||!name.trim()||busy) return
    if(file.size>1024**3){setError('原视频上传上限为 1 GiB；请使用本机模式');return}
    const run=new AbortController();controller.current=run;setBusy(true);setError('');setStatus('创建直播记录…')
    try {
      pending.current ??= await post<Source>('/sources',{name:name.trim(),mode:'uploaded',filename:file.name,
        rights:{status:rights?'self_owned':'review_needed'}},{signal:run.signal})
      setStatus('校验文件指纹…')
      const item=await uploadFile(pending.current,file,run.signal,n=>setStatus(n===1?'正在校验媒体…':`上传 ${Math.round(n*100)}%`))
      onImported(item)
    } catch(e) { if(!run.signal.aborted) setError(e instanceof Error?e.message:'上传未完成，可重新尝试') }
    finally {setBusy(false);setStatus('')}
  }
  return <div className="modal-backdrop" onKeyDown={e=>{if(e.key==='Escape'&&!busy)onClose()}}>
    <section className="import-modal" role="dialog" aria-modal="true" aria-labelledby="import-heading">
      <div className="modal-heading"><FileVideo size={17}/><h2 id="import-heading">导入直播录像</h2><button className="icon-button" aria-label="关闭" disabled={busy} onClick={onClose}><X size={16}/></button></div>
      <form onSubmit={submit}>
        <label>直播名称<input ref={input} value={name} disabled={busy} onChange={e=>{setName(e.target.value);pending.current=null}} placeholder="例如：运动相机新品讲解" required maxLength={200}/></label>
        <label className="file-picker"><FileVideo size={24}/><strong>{file?file.name:'选择原始录像'}</strong><span>MP4、MOV、MKV、WebM · 最大 1 GiB / 30 分钟</span>
          <input aria-label="原视频" type="file" accept=".mp4,.mov,.mkv,.webm" disabled={busy} required onChange={e=>{setFile(e.target.files?.[0]||null);pending.current=null}}/></label>
        <label className="check-label"><input type="checkbox" checked={rights} disabled={busy} onChange={e=>setRights(e.target.checked)}/>我拥有此录像，或已取得使用授权</label>
        <p className="field-note">原视频保存在你的私有工作区。上传支持分块续传，不会自动调用云模型。</p>
        {error&&<p className="error-message" role="alert">{error}</p>}
        <div className="modal-actions"><span role="status">{status}</span>{busy?<button type="button" className="button" onClick={()=>controller.current?.abort()}>暂停上传</button>:<button type="button" className="button" onClick={onClose}>取消</button>}<button className="button primary" disabled={!file||!name.trim()||busy}>上传并创建</button></div>
      </form>
    </section>
  </div>
}
