import {useEffect,useState} from 'react'
import {ChevronRight,FileVideo,Plus,Video} from 'lucide-react'
import {useNavigate,useParams,useSearchParams} from 'react-router-dom'
import {ListSearch,ListState,Pager,usePagedList} from '../../components/ListTools'
import {api} from '../../lib/http'
import SourceImport from './SourceImport'
import type {Source} from './api'
import JobDrawer from '../jobs/JobDrawer'
import LiveWorkspace from '../../pages/LiveWorkspace'
export function time(ms:number|null){if(ms===null)return '—';return Math.floor(ms/60000).toString().padStart(2,'0')+':'+Math.floor(ms/1000%60).toString().padStart(2,'0')}
export default function SourcesPage(){
  const {sourceId}=useParams(),navigate=useNavigate(),[params,setParams]=useSearchParams()
  const list=usePagedList<Source>('/sources'),{items,q,error,loading}=list
  const [importing,setImporting]=useState(false),[selected,setSelected]=useState<Source|null>(null),[detailError,setDetailError]=useState(''),[refresh,setRefresh]=useState(0),[showJobs,setShowJobs]=useState(false)
  useEffect(()=>{const c=new AbortController();setSelected(null);setDetailError('');if(sourceId)api<Source>('/sources/'+sourceId,{signal:c.signal}).then(item=>{if(!c.signal.aborted)setSelected(item)}).catch(e=>{if(!c.signal.aborted)setDetailError(e.message)});return()=>c.abort()},[sourceId,refresh])
  return <section className="workspace-page">
    <header className="location-bar"><Video size={15}/><button className="text-button" onClick={()=>navigate('/lives')}>直播</button>{selected&&<><ChevronRight size={12}/><span>{selected.name}</span></>}<span className="location-spacer"/><button className="button" onClick={()=>setShowJobs(v=>!v)}>任务</button><button className="button primary" onClick={()=>setImporting(true)}><Plus size={14}/>导入录像</button></header>
    {sourceId?(selected?<LiveWorkspace key={selected.id} source={selected} onSourceChanged={setSelected} clipId={params.get('clip')||undefined} onClipChange={id=>{const next=new URLSearchParams(params);if(id)next.set('clip',id);else next.delete('clip');setParams(next,{replace:true})}}/>:<ListState loading={!detailError} error={detailError} empty="" onRetry={()=>setRefresh(n=>n+1)}/>):<>
      <div className="page-title"><span className="eyebrow">工作区</span><h1>直播录像</h1><p>从一次完整讲解，找到值得留下的内容。</p></div>
      <div className="view-bar"><span>{list.total} 段录像</span><ListSearch label="搜索直播" value={q} onChange={list.search}/></div>
      {error||loading?<ListState loading={loading} error={error} empty="" onRetry={list.reload}/>:items.length?<div className="source-table"><div className="table-head"><span>录像名称</span><span>状态</span><span>时长</span><span>导入时间</span></div>{items.map(item=><button className="source-row" key={item.id} onClick={()=>navigate('/lives/'+item.id)}><span className="source-name"><FileVideo size={17}/><strong>{item.name}</strong></span><span className={'status-tag '+(item.revision_id?'ready':'')}>{item.revision_id?'已就绪':item.mode==='local'?'本机文件':'待上传'}</span><span>{time(item.duration_ms)}</span><span>{new Date(item.created_at).toLocaleDateString('zh-CN')}</span></button>)}</div>:<div className="state-panel empty-state"><div className="empty-icon"><Video size={24}/></div><h2>{q?'没有找到匹配的录像':'第一段好内容，从这里开始'}</h2><p>{q?'试试其他名称。':'导入商品讲解或直播回放，保留原始画面与声音。'}</p>{!q&&<button className="button" onClick={()=>setImporting(true)}><Plus size={14}/>导入录像</button>}</div>}<Pager page={list.page} total={list.total} onChange={list.turn}/>
    </>}
    {importing&&<SourceImport onClose={()=>{setImporting(false);list.reload()}} onImported={item=>{setImporting(false);navigate('/lives/'+item.id);list.reload()}}/>}
    {showJobs&&<JobDrawer sourceId={selected?.id} onClose={()=>setShowJobs(false)}/>}
  </section>
}
