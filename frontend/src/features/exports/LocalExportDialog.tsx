import {useEffect,useRef,useState,useSyncExternalStore} from 'react'
import {Check,Download,LoaderCircle,X} from 'lucide-react'
import type {Clip} from '../clips/types'
import type {Source} from '../sources/api'
import {ArchiveWriter,BlobSink} from '../../media/zipWriter'
import type {ArchiveSink} from '../../media/zipWriter'
import {exportLocalBatch,validateBatch} from '../../media/exportBatch'
import {currentBinding} from '../../media/fileBinding'
import {renderModeDescription} from '../../media/localRenderer'
import {mediaBusy,subscribeMedia} from '../../media/ffmpegRuntime'
type SaveWindow=Window&{showSaveFilePicker?:(options:{suggestedName:string;types:{description:string;accept:Record<string,string[]>}[]})=>Promise<{createWritable:()=>Promise<{write:(data:Uint8Array<ArrayBuffer>)=>Promise<void>;close:()=>Promise<void>;abort:()=>Promise<void>}>}>}
export default function LocalExportDialog({clips,source,onClose}:{clips:Clip[];source:Source;onClose:()=>void}){
  const canSave=typeof(window as SaveWindow).showSaveFilePicker==='function'
  const mediaIsBusy=useSyncExternalStore(subscribeMedia,mediaBusy,()=>false)
  const [method,setMethod]=useState(canSave?'file':'blob'),[mode,setMode]=useState<'exact'|'fast'>('exact'),[busy,setBusy]=useState(false),[error,setError]=useState(''),[stages,setStages]=useState<Record<number,string>>({}),[result,setResult]=useState(''),[url,setUrl]=useState('')
  const control=useRef<AbortController|null>(null),downloadURL=useRef('')
  useEffect(()=>()=>{control.current?.abort();if(downloadURL.current)URL.revokeObjectURL(downloadURL.current)},[])
  async function start(){let writer:ArchiveWriter|undefined;const controller=new AbortController();control.current=controller
    setBusy(true);setError('');setResult('');setStages({});if(downloadURL.current)URL.revokeObjectURL(downloadURL.current);setUrl('')
    try{validateBatch(clips,source)
      let sink:ArchiveSink,blob:BlobSink|undefined
      if(method==='file'){
        const picker=(window as SaveWindow).showSaveFilePicker;if(!picker)throw new Error('此浏览器不支持直接写文件，请改用浏览器下载')
        const handle=await picker.call(window,{suggestedName:'clip-studio-content.zip',types:[{description:'内容包 ZIP',accept:{'application/zip':['.zip']}}]});controller.signal.throwIfAborted()
        const stream=await handle.createWritable();sink={write:data=>stream.write(data as Uint8Array<ArrayBuffer>),close:()=>stream.close(),abort:()=>stream.abort()}
      }else{blob=new BlobSink();sink=blob}
      writer=new ArchiveWriter(sink)
      const report=await exportLocalBatch(clips,source,writer,mode,controller.signal,(index,message)=>setStages(old=>({...old,[index]:message})))
      controller.signal.throwIfAborted();await writer.finish()
      if(blob){downloadURL.current=URL.createObjectURL(blob.blob());setUrl(downloadURL.current)}
      setResult(`${report.completed.length} 条完成${report.failed.length?`，${report.failed.length} 条未完成，详情保留在清单中`:''} · ${(writer.bytes/1024**2).toFixed(2)} MiB`)
    }catch(e){await writer?.abort().catch(()=>{});if(controller.signal.aborted)setError('已停止本机导出，可重新开始；不会新增模型调用');else if((e as Error).name!=='AbortError')setError((e as Error).message)}finally{setBusy(false)}
  }
  return <div className="modal-backdrop"><section className="import-modal local-export-modal" role="dialog" aria-modal="true" aria-labelledby="local-export-title"><header className="modal-heading"><Download size={15}/><h2 id="local-export-title">本机导出 · {clips.length} 条</h2><button className="icon-button" aria-label="关闭本机导出" disabled={busy} onClick={onClose}><X size={15}/></button></header><div className="local-export-body"><p>生成本机校对包，保留文件哈希与版本回执。最终交付需上传成片核验并完成审核。</p><label>编码方式<select aria-label="编码方式" value={mode} disabled={busy} onChange={e=>setMode(e.target.value as 'exact'|'fast')}><option value="exact">精确重编码（推荐）</option><option value="fast">快速复制（关键帧切点可能偏移）</option></select></label><p className="field-note">{renderModeDescription(mode)}</p><label>保存方式<select aria-label="保存方式" value={method} disabled={busy} onChange={e=>setMethod(e.target.value)}>{canSave&&<option value="file">直接写入文件（内容包最大 250 MiB）</option>}<option value="blob">浏览器下载（内容包最大 64 MiB）</option></select></label><small>每批最多 10 条，每条最多 60 秒 / 64 MiB。单条失败会保留其余已完成内容，清单会说明失败项。</small><div className="local-export-items">{clips.map((clip,index)=><div key={clip.id}>{stages[index]?.startsWith('成片已生成')?<Check size={12}/>:busy&&stages[index]?<LoaderCircle size={12} className="spinning"/>:<span className="export-item-dot"/>}<div><strong>{clip.document.title}</strong><span>{stages[index]||`v${clip.number} · 等待开始`}</span></div></div>)}</div>{!currentBinding(source.id)&&<p className="context-notice">本机原视频未连接，请关闭此窗口并重新连接原文件。</p>}{mediaIsBusy&&!busy&&<p className="field-note">正在准备原片预览，完成后即可导出。</p>}{error&&<p className="error-message" role="alert">{error}</p>}{result&&<p className="export-result" role="status">{result}</p>}<div className="modal-actions">{url?<a className="button primary" href={url} download="clip-studio-content.zip"><Download size={12}/>下载 ZIP</a>:busy?<button className="button" onClick={()=>control.current?.abort()}>停止本机导出</button>:<button className="button primary" disabled={!currentBinding(source.id)||mediaIsBusy} onClick={start}>生成内容包</button>}</div></div></section></div>
}
