import {X} from 'lucide-react'
export default function ConfirmDialog({onCancel,onConfirm}:{onCancel:()=>void;onConfirm:()=>void}){
  return <div className="modal-backdrop"><section className="import-modal" role="dialog" aria-modal="true" aria-labelledby="discard-heading"><header className="modal-heading"><h2 id="discard-heading">有未保存的修改</h2><button className="icon-button" aria-label="关闭修改确认" onClick={onCancel}><X size={16}/></button></header><div className="confirm-dialog-content"><p>保存后才能用于渲染和交付，放弃后将恢复到当前已保存版本。</p><div className="modal-actions"><button className="button" type="button" onClick={onCancel}>继续编辑</button><button className="button" type="button" onClick={onConfirm}>放弃未保存修改</button></div></div></section></div>
}
