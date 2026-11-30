import { useState } from 'react'
import useToast from '../../hooks/useToast'
import { sendReceiptToWhatsApp } from '../../utils/whatsapp'
import { socioRecipients } from '../../utils/whatsappRecipients'
import WhatsAppRecipientMenu from '../shared/WhatsAppRecipientMenu'

export function WhatsAppIcon({ className = 'w-4 h-4' }) {
  return (
    <svg className={className} viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
      <path d="M.057 24l1.687-6.163c-1.041-1.804-1.588-3.849-1.587-5.946.003-6.556 5.338-11.891 11.893-11.891 3.181.001 6.167 1.24 8.413 3.488 2.245 2.248 3.481 5.236 3.48 8.414-.003 6.557-5.338 11.892-11.893 11.892-1.99-.001-3.951-.5-5.688-1.448l-6.305 1.654zm6.597-3.807c1.676.995 3.276 1.591 5.392 1.592 5.448 0 9.886-4.434 9.889-9.885.002-5.462-4.415-9.89-9.881-9.892-5.452 0-9.887 4.434-9.889 9.884-.001 2.225.651 3.891 1.746 5.634l-.999 3.648 3.742-.981zm11.387-5.464c-.074-.124-.272-.198-.57-.347-.297-.149-1.758-.868-2.031-.967-.272-.099-.47-.149-.669.149-.198.297-.768.967-.941 1.165-.173.198-.347.223-.644.074-.297-.149-1.255-.462-2.39-1.475-.883-.788-1.48-1.761-1.653-2.059-.173-.297-.018-.458.13-.606.134-.133.297-.347.446-.521.151-.172.2-.296.3-.495.099-.198.05-.372-.025-.521-.075-.148-.669-1.611-.916-2.206-.242-.579-.487-.501-.669-.51l-.57-.01c-.198 0-.52.074-.792.372s-1.04 1.016-1.04 2.479 1.065 2.876 1.213 3.074c.149.198 2.095 3.2 5.076 4.487.709.306 1.263.489 1.694.626.712.226 1.36.194 1.872.118.571-.085 1.758-.719 2.006-1.413.248-.695.248-1.29.173-1.414z" />
    </svg>
  )
}

function WhatsAppComprobanteButton({
  socio,
  comprobanteId,
  devolucionId,
  comprobanteCodigo,
  montoTotal,
  clubNombre,
  tipo = 'comprobante',
  comprobanteRef,
  autoDownload = true,
  variant = 'primary',
  label = 'WhatsApp',
  className = '',
}) {
  const [procesando, setProcesando] = useState(false)
  const { showToast } = useToast()
  const recipients = socioRecipients(socio)

  const send = async (recipient) => {
    if (procesando) return
    setProcesando(true)
    try {
      await sendReceiptToWhatsApp({
        socio,
        phone: recipient.phone,
        comprobanteId,
        devolucionId,
        comprobanteCodigo,
        montoTotal,
        clubNombre,
        tipo,
        comprobanteRef,
        autoDownload,
        onToast: showToast,
      })
    } finally {
      setProcesando(false)
    }
  }

  const baseClass = 'inline-flex items-center justify-center gap-2 px-4 h-10 min-w-[125px] rounded-md font-semibold text-base transition-colors whitespace-nowrap shrink-0'
  const enabledClass = {
    primary: 'bg-[#25D366] hover:bg-[#20ba5a] text-white shadow-sm cursor-pointer',
    secondary: 'border border-emerald-600/40 text-emerald-700 hover:bg-emerald-50 cursor-pointer',
  }
  const disabledClass = {
    primary: 'bg-[#25D366]/40 text-white cursor-not-allowed opacity-60',
    secondary: 'border border-outline-variant/40 text-on-surface-variant/40 cursor-not-allowed opacity-60',
  }

  return (
    <WhatsAppRecipientMenu recipients={recipients} onSend={send}>
      {({ recipient, disabledReason, onClick, chooses, ...menuProps }) => {
        const title = disabledReason || (chooses
          ? 'Elegir a qué familiar enviarle el comprobante'
          : `Enviar comprobante por WhatsApp a ${recipient.name} (${recipient.phone})`)
        const disabled = Boolean(disabledReason) || procesando
        return (
          <button
            {...menuProps}
            type="button"
            onClick={onClick}
            disabled={disabled}
            title={title}
            aria-label={title}
            className={`${baseClass} ${(disabledReason ? disabledClass : enabledClass)[variant === 'primary' ? 'primary' : 'secondary']} ${className}`}
          >
            {procesando ? (
              <span className="material-symbols-outlined text-base animate-spin">progress_activity</span>
            ) : (
              <WhatsAppIcon className="w-4 h-4 shrink-0" />
            )}
            <span>{procesando ? 'Preparando...' : label}</span>
            {chooses && !procesando && <span className="material-symbols-outlined text-[18px]" aria-hidden="true">expand_more</span>}
          </button>
        )
      }}
    </WhatsAppRecipientMenu>
  )
}

export default WhatsAppComprobanteButton
