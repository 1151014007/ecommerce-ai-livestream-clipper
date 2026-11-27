import { useEffect,useState } from 'react'
import { ChevronRight, FileVideo, Plus, Search, Video } from 'lucide-react'
import { api } from '../../lib/http'
import SourceImport from './SourceImport'
import type { Source } from './api'
import JobDrawer from '../jobs/JobDrawer'

export function time(ms:number|null) {if(ms===null)return'—';return `${Math.floor(ms/60000).toString().padStart(2,'0')}:${Math.floor(ms/1000%60).toString().padStart(2,'0')}`}
export default function SourcesPage() {
  const [items,setItems]=useState<Source[]>([]),[q,setQ]=useState(''),[error,setError]=useState(''),[loading,setLoading]=useState(true)
  const [importing,setImporting]=useState(false),[selected,setSelected]=useState<Source|null>(null),[refresh,setRefresh]=useState(0)
  const [showJobs,setShowJobs]=useState(false)
  useEffect(()=>{const c=new AbortController();const timer=setTimeout(()=>{setLoading(true);api<{items:Source[]}>('/sources?q='+encodeURIComponent(q),{signal:c.signal}).then(x=>{setItems(x.items);setError('')}).catch(e=>{if(!c.signal.aborted)setError(e.message)}).finally(()=>{if(!c.signal.aborted)setLoading(false)})},150);return()=>{clearTimeout(timer);c.abort()}},[q,refresh])
  return <section className="workspace-page">
    <header className="location-bar"><Video size={15}/><button className="text-button" onClick={()=>setSelected(null)}>直播</button>{selected&&<><ChevronRight size={12}/><span>{selected.name}</span></>}<span className="location-spacer"/><button className="button" onClick={()=>setShowJobs(v=>!v)}>任务</button><button className="button primary" onClick={()=>setImporting(true)}><Plus size={14}/>导入录像</button></header>
    {selected?<><div className="page-title"><h1>{selected.name}</h1><p>原始录像 · {time(selected.duration_ms)} · {selected.verification==='server_decoded'?'已校验':'待处理'}</p></div><div className="source-preview">{selected.verification==='server_decoded'&&selected.metadata.browser_playable?<video controls src={`/api/v1/sources/${selected.id}/media`}/>:<div className="empty-preview"><FileVideo size={32}/><p>{selected.mode==='local'?'需要连接本机文件':selected.revision_id?'此视频需转换为浏览器可播放格式':'原视频尚未上传完成'}</p></div>}</div></>:<>
      <div className="page-title"><span className="eyebrow">工作区</span><h1>直播录像</h1><p>从一次完整讲解，找到值得留下的内容。</p></div>
      <div className="view-bar"><span>{items.length} 段录像</span><div className="search-input"><Search size={13}/><input aria-label="搜索直播" placeholder="搜索直播…" value={q} onChange={e=>setQ(e.target.value)}/></div></div>
      {error?<div className="state-panel"><p role="alert">{error}</p><button className="button" onClick={()=>setRefresh(n=>n+1)}>重新加载</button></div>:loading?<div className="state-panel">正在加载录像…</div>:items.length?<div className="source-table"><div className="table-head"><span>录像名称</span><span>状态</span><span>时长</span><span>导入时间</span></div>{items.map(item=><button className="source-row" key={item.id} onClick={()=>setSelected(item)}><span className="source-name"><FileVideo size={17}/><strong>{item.name}</strong></span><span className={'status-tag '+(item.revision_id?'ready':'')}>{item.revision_id?'已就绪':item.mode==='local'?'本机文件':'待上传'}</span><span>{time(item.duration_ms)}</span><span>{new Date(item.created_at).toLocaleDateString('zh-CN')}</span></button>)}</div>:<div className="state-panel empty-state"><div className="empty-icon"><Video size={24}/></div><h2>{q?'没有找到匹配的录像':'第一段好内容，从这里开始'}</h2><p>{q?'试试其他名称。':'导入商品讲解或直播回放，保留原始画面与声音。'}</p>{!q&&<button className="button" onClick={()=>setImporting(true)}><Plus size={14}/>导入录像</button>}</div>}
    </>}
    {importing&&<SourceImport onClose={()=>setImporting(false)} onImported={item=>{setImporting(false);setSelected(item);setRefresh(n=>n+1)}}/>}
    {showJobs&&<JobDrawer sourceId={selected?.id} onClose={()=>setShowJobs(false)}/>}
  </section>
}
