import {useEffect,useState} from 'react'
import {api} from '../../lib/http'
import type {Product} from '../transcripts/types'
import type {ClipDocument} from './types'
export default function ClipProduct({document:doc,onChange}:{document:ClipDocument;onChange:(doc:ClipDocument)=>void}){
  const [products,setProducts]=useState<Product[]>([]),[error,setError]=useState('')
  useEffect(()=>{const c=new AbortController();api<{items:Product[]}>(`/sources/${doc.source_id}/products`,{signal:c.signal}).then(r=>{if(!c.signal.aborted)setProducts(r.items)}).catch(e=>{if(!c.signal.aborted)setError(e.message)});return()=>c.abort()},[doc.source_id])
  function eligible(p:Product){return p.confirmed&&!p.archived&&p.transcript_revision_id===doc.transcript_revision_id&&doc.segment_ids.length>0&&doc.segment_ids.every(id=>p.segment_ids.includes(id))}
  return <fieldset className="editor-section"><legend>商品归属 <small>仅可关联已确认、且覆盖当前引用台词的商品</small></legend><label>关联 SKU<select value={doc.product_id||''} onChange={e=>onChange({...doc,product_id:e.target.value||null})}><option value="">暂不关联商品</option>{products.map(p=><option key={p.id} value={p.id} disabled={!eligible(p)}>{p.name} · {p.sku}{eligible(p)?'':'（需要确认讲解归属）'}</option>)}</select></label>{error&&<p className="error-message" role="alert">{error}</p>}</fieldset>
}
