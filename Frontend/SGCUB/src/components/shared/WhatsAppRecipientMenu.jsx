import { Menu } from '@mantine/core'
import { hasWhatsAppPhone, noPhoneReason } from '../../utils/whatsappRecipients'

const stopPropagation = (event) => event.stopPropagation()

export default function WhatsAppRecipientMenu({ recipients, onSend, children }) {
  if (recipients.length <= 1) {
    const recipient = recipients[0]
    const disabledReason = recipient && hasWhatsAppPhone(recipient.phone) ? '' : noPhoneReason(recipient)
    return children({
      recipient,
      disabledReason,
      onClick: () => {
        if (!disabledReason) onSend(recipient)
      },
    })
  }

  return (
    <div className="inline-flex" onClick={stopPropagation} onKeyDown={stopPropagation}>
      <Menu position="bottom-end" shadow="md" width={300} withinPortal>
        <Menu.Target>
          {children({ recipient: null, disabledReason: '', onClick: undefined, chooses: true })}
        </Menu.Target>
        <Menu.Dropdown className="p-1">
          <Menu.Label>Es menor: elegí a qué familiar enviárselo</Menu.Label>
          {recipients.map((recipient) => {
            const reachable = hasWhatsAppPhone(recipient.phone)
            return (
              <Menu.Item key={recipient.key} disabled={!reachable} onClick={() => onSend(recipient)}>
                <span className="block text-base text-on-surface">{recipient.name}</span>
                <span className="block text-sm text-on-surface-variant">
                  {[recipient.detail, reachable ? recipient.phone : 'Sin teléfono cargado'].filter(Boolean).join(' · ')}
                </span>
              </Menu.Item>
            )
          })}
        </Menu.Dropdown>
      </Menu>
    </div>
  )
}
