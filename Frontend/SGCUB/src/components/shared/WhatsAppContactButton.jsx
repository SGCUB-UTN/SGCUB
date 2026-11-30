import { openWhatsAppChat } from '../../utils/whatsapp'
import { whatsAppRecipients } from '../../utils/whatsappRecipients'
import { WhatsAppIcon } from '../finanzas/WhatsAppComprobanteButton'
import RowIconButton from './RowIconButton'
import WhatsAppRecipientMenu from './WhatsAppRecipientMenu'

export default function WhatsAppContactButton({ name, phone, minor = false, contacts = [], messageFor }) {
  const recipients = whatsAppRecipients({ name, phone, minor, contacts })
  const send = (recipient) => openWhatsAppChat({ phone: recipient.phone, message: messageFor(recipient.contact) })

  return (
    <WhatsAppRecipientMenu recipients={recipients} onSend={send}>
      {({ recipient, disabledReason, onClick, chooses }) => (
        <RowIconButton
          tone="whatsapp"
          label={chooses ? `Elegir a qué familiar de ${name} escribirle por WhatsApp` : `Escribir a ${recipient?.name ?? name} por WhatsApp`}
          disabledReason={disabledReason}
          onClick={onClick}
        >
          <WhatsAppIcon className="w-[18px] h-[18px]" />
        </RowIconButton>
      )}
    </WhatsAppRecipientMenu>
  )
}
