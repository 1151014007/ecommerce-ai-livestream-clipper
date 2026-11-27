import {useEffect} from 'react'
const selector='button:not(:disabled),input:not(:disabled),select:not(:disabled),textarea:not(:disabled),a[href],[tabindex="0"]'
export default function DialogFocus(){
  useEffect(()=>{
    const opened=new Map<HTMLElement,HTMLElement|null>()
    function visible(){return Array.from(document.querySelectorAll<HTMLElement>('[role="dialog"][aria-modal="true"]')).filter(el=>el.getClientRects().length>0)}
    function sync(){
      for(const [el,previous] of opened)if(!el.isConnected){opened.delete(el);if(previous?.isConnected)previous.focus()}
      for(const el of visible())if(!opened.has(el)){opened.set(el,document.activeElement as HTMLElement);if(!el.contains(document.activeElement))(el.querySelector<HTMLElement>('input:not([type="file"]):not(:disabled)')||el.querySelector<HTMLElement>(selector))?.focus()}
    }
    const observer=new MutationObserver(sync);observer.observe(document.body,{childList:true,subtree:true});sync()
    function key(event:KeyboardEvent){
      const dialog=visible().at(-1);if(!dialog)return
      if(event.key==='Escape'){const close=dialog.querySelector<HTMLButtonElement>('button[aria-label^="关闭"]:not(:disabled)');if(close){event.preventDefault();event.stopPropagation();close.click()}return}
      if(event.key!=='Tab')return
      const nodes=Array.from(dialog.querySelectorAll<HTMLElement>(selector)).filter(el=>el.getClientRects().length>0)
      if(!nodes.length){event.preventDefault();return}
      const index=nodes.indexOf(document.activeElement as HTMLElement)
      if(index<0||(!event.shiftKey&&index===nodes.length-1)||(event.shiftKey&&index===0)){event.preventDefault();nodes[event.shiftKey?nodes.length-1:0].focus()}
    }
    document.addEventListener('keydown',key,true)
    return()=>{observer.disconnect();document.removeEventListener('keydown',key,true)}
  },[])
  return null
}
