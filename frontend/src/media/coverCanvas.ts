let font:Promise<void>|undefined
async function fontReady(){
  font??=new FontFace('ClipStudio CJK',"url('/fonts/NotoSansCJKsc-Regular.otf')").load().then(face=>{document.fonts.add(face)}).catch(e=>{font=undefined;throw e})
  return font
}
export async function coverCaption(bytes:Uint8Array,text:string,signal:AbortSignal){
  if(!text)return bytes
  await fontReady();signal.throwIfAborted()
  const bitmap=await createImageBitmap(new Blob([bytes as Uint8Array<ArrayBuffer>],{type:'image/png'}))
  try{
    const canvas=document.createElement('canvas');canvas.width=bitmap.width;canvas.height=bitmap.height
    const ctx=canvas.getContext('2d');if(!ctx)throw new Error('浏览器无法生成封面')
    ctx.drawImage(bitmap,0,0)
    const size=Math.max(14,Math.round(Math.min(canvas.width,canvas.height)*.055));ctx.font=`${size}px 'ClipStudio CJK'`
    const lines:string[]=[];let line=''
    for(const char of text.replace(/\r/g,'')){if(char==='\n'||ctx.measureText(line+char).width>canvas.width*.84){lines.push(line);line=char==='\n'?'':char}else line+=char}
    if(line)lines.push(line)
    const visible=lines.slice(0,4),top=Math.max(0,canvas.height-visible.length*(size+6)-canvas.height*.1)
    ctx.fillStyle='#191c23';ctx.fillRect(0,top-12,canvas.width,canvas.height-top+12);ctx.fillStyle='#fff';ctx.textBaseline='top'
    visible.forEach((value,index)=>ctx.fillText(value,canvas.width*.08,top+index*(size+6)))
    signal.throwIfAborted()
    const blob=await new Promise<Blob>((resolve,reject)=>canvas.toBlob(b=>b?resolve(b):reject(new Error('封面生成失败')),'image/png'))
    return new Uint8Array(await blob.arrayBuffer())
  }finally{bitmap.close()}
}
