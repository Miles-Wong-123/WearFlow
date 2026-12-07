import { useEffect, useRef, type ReactNode } from 'react'
import { X } from 'lucide-react'

export function Dialog({ open, title, closeLabel, onClose, children }: {
  open: boolean
  title: string
  closeLabel: string
  onClose: () => void
  children: ReactNode
}) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const dialog = ref.current
    if (open && !dialog?.open) dialog?.showModal()
    if (!open && dialog?.open) dialog.close()
  }, [open])
  return <dialog ref={ref} className="dialog" aria-label={title} onCancel={event => {
    event.preventDefault()
    onClose()
  }}>
    <div className="dialog-head"><h2>{title}</h2><button className="icon-button" onClick={onClose} aria-label={closeLabel}><X size={20} /></button></div>
    {open && children}
  </dialog>
}
