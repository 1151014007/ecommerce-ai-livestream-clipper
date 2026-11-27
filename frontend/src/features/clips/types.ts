export type Cue={id:string;start_ms:number;end_ms:number;text:string}
export type ClipDocument={source_id:string;transcript_revision_id:string|null;segment_ids:string[];product_id:string|null;range:{start_ms:number;end_ms:number};ratio:'original'|'1:1'|'3:4'|'9:16';crop_center:{x:number;y:number};title:string;cover_ms:number;cues:Cue[];copy:string;cover_text:string;burn_subtitles:boolean}
export type Clip={id:string;source_id?:string;revision_id:string;number:number;document:ClipDocument;document_hash:string;active_render_id:string|null;approved_revision_id:string|null}
