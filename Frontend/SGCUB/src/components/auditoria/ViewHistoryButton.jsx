import { useState } from 'react'
import { SecondaryButton } from '../personas/tabs/parts'
import { TEXT_BUTTON_CLASS } from '../shared/textButton'
import AuditHistoryModal from './AuditHistoryModal'

export default function ViewHistoryButton({ entidad, label = 'Ver historial', variant = 'secondary' }) {
  const [open, setOpen] = useState(false)
  if (!entidad?.tipo || !(entidad.id || entidad.etiqueta)) return null
  return (
    <>
      {variant === 'text' ? (
        <button type="button" onClick={() => setOpen(true)} className={`${TEXT_BUTTON_CLASS} self-start text-base`}>
          <span className="material-symbols-outlined text-[20px]" aria-hidden="true">timeline</span>
          {label}
        </button>
      ) : (
        <SecondaryButton icon="timeline" onClick={() => setOpen(true)}>{label}</SecondaryButton>
      )}
      {open && <AuditHistoryModal entidad={entidad} opened onClose={() => setOpen(false)} />}
    </>
  )
}
