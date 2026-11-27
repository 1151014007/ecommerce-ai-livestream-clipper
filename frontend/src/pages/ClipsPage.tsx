import {Link,useNavigate,useParams} from 'react-router-dom'
import {useEffect,useState} from 'react'
import {Scissors} from 'lucide-react'
import {api} from '../lib/http'
import type {Clip} from '../features/clips/types'
import {ListSearch,ListState,Pager,usePagedList} from '../components/ListTools'
import {clock} from '../features/transcripts/types'
export function OpenClip(){const {clipId}=useParams(),navigate=useNavigate(),[error,setError]=useState(''),[attempt,setAttempt]=useState(0)
  useEffect(()=>{const c=new AbortController();api<Clip>('/clips/'+clipId,{signal:c.signal}).then(clip=>{if(!c.signal.aborted)navigate('/lives/'+clip.document.source_id+'?clip='+clip.id,{replace:true})}).catch(e=>{if(!c.signal.aborted)setError(e.message)});return()=>c.abort()},[clipId,navigate,attempt])
  return <section className="workspace-page"><ListState loading={!error} error={error} empty="" onRetry={()=>setAttempt(n=>n+1)}/></section>
}
export default function ClipsPage(){const list=usePagedList<Clip>('/clips')
  return <section className="workspace-page"><header className="location-bar"><Scissors size={16}/><span>切片</span><span className="location-spacer"/><Link className="button" to="/lives">前往直播</Link></header>
    <div className="page-title"><span className="eyebrow">内容工作区</span><h1>切片</h1><p>从原始讲解到可交付内容，每段都有据可查。</p></div>
    <div className="view-bar"><span>{list.total} 条切片</span><ListSearch label="搜索切片" value={list.q} onChange={list.search}/></div>
    {list.error||list.loading||!list.items.length?<ListState loading={list.loading} error={list.error} empty={list.q?'没有匹配的切片':'在直播工作区勾选台词，创建第一条切片。'} onRetry={list.reload}/>:<div className="record-list"><div className="record-head"><span>切片名称</span><span>原片范围</span><span>画幅</span><span>当前状态</span></div>{list.items.map(c=><Link className="record-row" to={'/clips/'+c.id} key={c.id}><span><Scissors size={15}/><strong>{c.document.title}</strong><small>v{c.number}</small></span><span>{clock(c.document.range.start_ms)} – {clock(c.document.range.end_ms)}</span><span>{c.document.ratio==='original'?'原比例':c.document.ratio}</span><span className={'status-tag '+(c.approved_revision_id===c.revision_id?'ready':'')}>{c.approved_revision_id===c.revision_id?'版本已确认':c.active_render_id?'待审核':'待渲染'}</span></Link>)}</div>}
    <Pager page={list.page} total={list.total} onChange={list.turn}/>
  </section>
}
