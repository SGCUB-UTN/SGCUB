import { useState } from 'react'
import ComprobanteDetailModal from '../finanzas/ComprobanteDetailModal'
import { TEXT_BUTTON_CLASS } from '../shared/textButton'

const RECEIPT_Z_INDEX = 400

export default function ViewReceiptButton({ comprobanteId }) {
  const [open, setOpen] = useState(false)
  if (!comprobanteId) return null
  return (
    <>
      <button type="button" onClick={() => setOpen(true)} className={`${TEXT_BUTTON_CLASS} self-start text-base`}>
        <span className="material-symbols-outlined text-[20px]" aria-hidden="true">receipt_long</span>
        Ver comprobante
      </button>
      {open && (
        <ComprobanteDetailModal
          comprobanteId={comprobanteId}
          opened
          onClose={() => setOpen(false)}
          readOnly
          zIndex={RECEIPT_Z_INDEX}
          showHistory={false}
        />
      )}
    </>
  )
}
