import {ChevronLeft,ChevronRight,Search} from 'lucide-react'
import {useEffect,useState} from 'react'
import {useSearchParams} from 'react-router-dom'
import {api} from '../lib/http'
export function usePagedList<T>(endpoint:string){
  const [params,setParams]=useSearchParams(),q=params.get('q')||'',page=Math.max(0,Math.min(100000,Number(params.get('page'))||0))
  const [items,setItems]=useState<T[]>([]),[total,setTotal]=useState(0),[error,setError]=useState(''),[loading,setLoading]=useState(true),[refresh,setRefresh]=useState(0)
  useEffect(()=>{const c=new AbortController();setLoading(true)
    const timer=setTimeout(()=>api<{items:T[];total:number}>(endpoint+'?q='+encodeURIComponent(q)+'&offset='+page*20+'&limit=20',{signal:c.signal}).then(r=>{if(!c.signal.aborted){setItems(r.items);setTotal(r.total);setError('')}}).catch(e=>{if(!c.signal.aborted)setError(e.message)}).finally(()=>{if(!c.signal.aborted)setLoading(false)}),120)
    return()=>{c.abort();clearTimeout(timer)}
  },[endpoint,q,page,refresh])
  function search(value:string){const next=new URLSearchParams(params);if(value)next.set('q',value);else next.delete('q');next.delete('page');setParams(next,{replace:true})}
  function turn(value:number){const next=new URLSearchParams(params);if(value)next.set('page',String(value));else next.delete('page');setParams(next)}
  return {items,total,error,loading,q,page,search,turn,reload:()=>setRefresh(n=>n+1)}
}
export function ListSearch({label,value,onChange}:{label:string;value:string;onChange:(s:string)=>void}){return <div className="search-input"><Search size={14}/><input aria-label={label} placeholder={label+'…'} value={value} onChange={e=>onChange(e.target.value)}/></div>}
export function Pager({page,total,onChange}:{page:number;total:number;onChange:(n:number)=>void}){return total>20?<footer className="list-pager"><span>{page*20+1}–{Math.min(total,(page+1)*20)} / {total}</span><button className="button" aria-label="上一页" disabled={!page} onClick={()=>onChange(page-1)}><ChevronLeft size={14}/></button><button className="button" aria-label="下一页" disabled={(page+1)*20>=total} onClick={()=>onChange(page+1)}><ChevronRight size={14}/></button></footer>:null}
export function ListState({loading,error,empty,onRetry}:{loading:boolean;error:string;empty:string;onRetry:()=>void}){return <div className="state-panel">{error?<><p role="alert">{error}</p><button className="button" onClick={onRetry}>重新加载</button></>:loading?<span role="status">正在读取工作区…</span>:<p>{empty}</p>}</div>}
