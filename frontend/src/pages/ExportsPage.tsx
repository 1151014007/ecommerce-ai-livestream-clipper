import {useEffect,useState} from 'react'
import {Link,useParams} from 'react-router-dom'
import {Archive,ArrowUpRight,CheckCircle2} from 'lucide-react'
import {api} from '../lib/http'
import {ListSearch,ListState,Pager,usePagedList} from '../components/ListTools'
type PackageItem={clip_id:string;title:string;verification:string;source_verification:string;files:{path:string;sha256:string;size_bytes:number}[]}
type Bundle={id:string;source_id:string;state:string;sha256:string;size_bytes:number;created_at:string;manifest:{completed:PackageItem[];failed:{message?:string;code?:string;clip_id?:string}[]}}
function BundleDetail({id}:{id:string}){const [data,setData]=useState<Bundle|null>(null),[error,setError]=useState(''),[refresh,setRefresh]=useState(0)
  useEffect(()=>{const c=new AbortController();api<Bundle>('/exports/'+id,{signal:c.signal}).then(r=>{if(!c.signal.aborted){setData(r);setError('')}}).catch(e=>{if(!c.signal.aborted)setError(e.message)});return()=>c.abort()},[id,refresh])
  if(error||!data)return <ListState loading={!error} error={error} empty="" onRetry={()=>setRefresh(n=>n+1)}/>
  return <div className="package-detail"><div className="package-summary"><Archive size={25}/><div><h1>内容交付包</h1><p>{data.manifest.completed.length} 段完成{data.manifest.failed.length?' · '+data.manifest.failed.length+' 段未完成':''} · {(data.size_bytes/1024**2).toFixed(2)} MiB</p></div><a className="button primary" href={'/api/v1/exports/'+id+'/file'} download>下载内容包</a></div>
    <dl className="hash-summary"><dt>SHA-256</dt><dd>{data.sha256}</dd><dt>包状态</dt><dd>{data.state==='partial_failed'?'部分完成':'已完成核验'}</dd></dl>
    {data.manifest.completed.map(item=><article className="package-item" key={item.clip_id}><header><CheckCircle2 size={16}/><h2>{item.title}</h2><Link to={'/clips/'+item.clip_id}>查看当前稿 <ArrowUpRight size={13}/></Link></header><p>成片：服务器已解码核验 · {item.source_verification==='client_reported'?'来源指纹由浏览器报告':'服务器持有原片'}</p><div>{item.files.map(f=><div className="file-fact" key={f.path}><span>{f.path.split('/').pop()}</span><small>{(f.size_bytes/1024).toFixed(1)} KiB</small><code>{f.sha256}</code></div>)}</div></article>)}
    {data.manifest.failed.map((item,i)=><p className="workspace-notice" key={i}>{item.message||item.code||'该片段未完成，请检查任务记录'}</p>)}
    <p className="package-note">此包保留导出时的审核版本。后续修改会形成新稿，不会改变已下载的文件。素材中心接收接口尚未配置。</p><Link className="button" to={'/lives/'+data.source_id}>返回原片工作区</Link>
  </div>
}
export default function ExportsPage(){const {exportId}=useParams(),list=usePagedList<Bundle>('/exports')
  return <section className="workspace-page"><header className="location-bar"><Archive size={16}/><Link className="text-button" to="/exports">导出</Link>{exportId&&<span>/ 内容包</span>}</header>{exportId?<BundleDetail key={exportId} id={exportId}/>:<><div className="page-title"><span className="eyebrow">内容工作区</span><h1>导出记录</h1><p>保留审核版本、来源与校验值，下载后仍可追溯。</p></div><div className="view-bar"><span>{list.total} 个内容包</span><ListSearch label="搜索导出" value={list.q} onChange={list.search}/></div>{list.error||list.loading||!list.items.length?<ListState loading={list.loading} error={list.error} empty={list.q?'没有匹配的内容包':'确认切片版本后，便可生成内容交付包。'} onRetry={list.reload}/>:<div className="export-records">{list.items.map(item=><Link to={'/exports/'+item.id} className="export-record" key={item.id}><Archive size={19}/><div><strong>{item.manifest.completed.map(i=>i.title).join(' / ')||'内容包'}</strong><p>{new Date(item.created_at).toLocaleString('zh-CN')} · {(item.size_bytes/1024**2).toFixed(2)} MiB</p></div><span className="status-tag">{item.state==='partial_failed'?'部分完成':'服务器已核验'}</span><ArrowUpRight size={15}/></Link>)}</div>}<Pager page={list.page} total={list.total} onChange={list.turn}/></>}</section>
}
