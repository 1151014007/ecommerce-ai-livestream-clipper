import {useEffect,useState} from 'react'
import {api} from '../../lib/http'
import type {Transcript} from '../transcripts/types'
import {clock} from '../transcripts/types'
export default function HistoricalTranscript({sourceId,revisionId}:{sourceId:string;revisionId:string}){
  const [document,setDocument]=useState<Transcript|null>(null),[error,setError]=useState('')
  useEffect(()=>{const controller=new AbortController();api<Transcript>('/sources/'+sourceId+'/transcript/revisions/'+revisionId,{signal:controller.signal}).then(r=>{if(!controller.signal.aborted)setDocument(r)}).catch(e=>{if(!controller.signal.aborted)setError(e.message)});return()=>controller.abort()},[sourceId,revisionId])
  return <div className="historical-transcript"><p>当前人工稿保持不变</p><small>历史转写只供对照，可将核实的原话手工合并到当前稿。</small>{error&&<p role="alert">{error}</p>}{document?<><strong>历史 v{document.number}</strong>{document.segments.map((s,i)=><p key={s.id||i}><small>{clock(s.start_ms)} </small><span>{s.text}</span></p>)}</>:!error&&<p>读取历史转写…</p>}</div>
}
