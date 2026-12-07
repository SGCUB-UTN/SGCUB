import { SecondaryButton } from '../personas/tabs/parts'
import useDialogFocus from '../shared/useDialogFocus'
import EmailPreview from './EmailPreview'

export default function PreviewModal({ isOpen, onClose, asunto, cuerpo, sample = null }) {
  const dialogRef = useDialogFocus(isOpen, onClose)

  if (!isOpen) return null

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/50 backdrop-blur-xs"
      role="dialog"
      aria-modal="true"
      aria-labelledby="preview-modal-title"
    >
      <div ref={dialogRef} className="bg-surface-container-lowest border border-outline-variant/50 rounded-xl shadow-xl w-full max-w-2xl max-h-[90vh] flex flex-col overflow-hidden">
        <div className="px-6 py-4 border-b border-outline-variant/40 bg-surface-container-low flex items-center justify-between gap-4">
          <div className="flex items-center gap-2.5">
            <span className="material-symbols-outlined text-[20px] text-primary" aria-hidden="true">
              visibility
            </span>
            <h2 id="preview-modal-title" className="text-base font-bold text-on-surface">
              Así llega el email
            </h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="w-8 h-8 rounded-lg flex items-center justify-center text-on-surface-variant hover:bg-surface-container hover:text-on-surface transition-colors cursor-pointer"
            aria-label="Cerrar vista previa"
          >
            <span className="material-symbols-outlined text-[20px]" aria-hidden="true">close</span>
          </button>
        </div>

        <div className="p-6 overflow-y-auto flex-1 bg-surface-container/30">
          <EmailPreview asunto={asunto} cuerpo={cuerpo} sample={sample} />
        </div>

        <div className="px-6 py-3.5 border-t border-outline-variant/40 bg-surface-container-low flex justify-end">
          <SecondaryButton type="button" onClick={onClose}>
            Cerrar
          </SecondaryButton>
        </div>
      </div>
    </div>
  )
}
