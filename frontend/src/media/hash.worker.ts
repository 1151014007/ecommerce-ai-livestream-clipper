import { hashStream } from './hashFile'
self.onmessage=async(event:MessageEvent<{file:File}>)=>{
  try{self.postMessage({sha256:await hashStream(event.data.file,undefined,progress=>self.postMessage({progress}))})}
  catch{self.postMessage({error:true})}
}
