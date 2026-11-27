import { Search,X } from 'lucide-react'
export default function TranscriptSearch({value,onChange}:{value:string;onChange:(q:string)=>void}){
  return <div className="transcript-search"><Search size={13}/><input aria-label="搜索台词" placeholder="搜索原话或商品关键词…" value={value} onChange={e=>onChange(e.target.value)}/>{value&&<button className="icon-button" aria-label="清空搜索" onClick={()=>onChange('')}><X size={12}/></button>}</div>
}
