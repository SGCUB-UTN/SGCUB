import { Menu } from '@mantine/core'
import { openWhatsAppChat } from '../../utils/whatsapp'
import { WhatsAppIcon } from '../finanzas/WhatsAppComprobanteButton'
import RowIconButton from './RowIconButton'

const MENU_TRIGGER_CLASS = 'inline-flex items-center justify-center size-9 rounded-md border border-emerald-200 text-emerald-700 hover:bg-emerald-50 transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/60'

const hasPhone = (phone) => String(phone ?? '').replace(/\D/g, '').length >= 6

const stopPropagation = (event) => event.stopPropagation()

export default function WhatsAppContactButton({ name, phone, minor = false, contacts = [], messageFor }) {
  const send = (number, contact) => openWhatsAppChat({ phone: number, message: messageFor(contact) })

  if (!minor) {
    return (
      <RowIconButton
        tone="whatsapp"
        label={`Escribir a ${name} por WhatsApp`}
        disabledReason={hasPhone(phone) ? '' : 'No tiene un teléfono cargado'}
        onClick={() => send(phone)}
      >
        <WhatsAppIcon className="w-[18px] h-[18px]" />
      </RowIconButton>
    )
  }

  if (contacts.length === 0) {
    return (
      <RowIconButton tone="whatsapp" label={`Escribir por WhatsApp a un familiar de ${name}`} disabledReason="Es menor y no tiene familiares cargados">
        <WhatsAppIcon className="w-[18px] h-[18px]" />
      </RowIconButton>
    )
  }

  return (
    <div className="inline-flex" onClick={stopPropagation} onKeyDown={stopPropagation}>
      <Menu position="bottom-end" shadow="md" width={280} withinPortal>
        <Menu.Target>
          <button
            type="button"
            aria-label={`Escribir por WhatsApp a un familiar de ${name}`}
            title="Elegir a qué familiar escribirle"
            className={MENU_TRIGGER_CLASS}
          >
            <WhatsAppIcon className="w-[18px] h-[18px]" />
          </button>
        </Menu.Target>
        <Menu.Dropdown className="p-1">
          <Menu.Label>Es menor: elegí a quién escribirle</Menu.Label>
          {contacts.map((contact) => (
            <Menu.Item
              key={`${contact.nombre}-${contact.apellido}-${contact.relacion}`}
              disabled={!hasPhone(contact.telefono)}
              onClick={() => send(contact.telefono, contact)}
            >
              <span className="block text-base text-on-surface">{contact.nombre} {contact.apellido} ({contact.relacion})</span>
              <span className="block text-sm text-on-surface-variant">
                {hasPhone(contact.telefono) ? contact.telefono : 'Sin teléfono cargado'}
                {contact.responsable_legal && ' · Responsable legal'}
              </span>
            </Menu.Item>
          ))}
        </Menu.Dropdown>
      </Menu>
    </div>
  )
}
