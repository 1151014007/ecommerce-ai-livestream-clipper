import type {ClipDocument} from '../clips/types'
export type Artifact={id:string;verification:'server_decoded'|'client_reported';document_hash:string;document:ClipDocument;files:Record<string,{sha256:string;size_bytes:number}>;media:{width:number;height:number;duration_ms:number;video_codec:string;audio_codec:string|null}}
