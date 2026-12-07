import { useMemo } from 'react'
import NotifyEmailDialog from '../comunicaciones/NotifyEmailDialog'
import { formatAmount } from '../personas/format'

const defaultMessage = (rows) => {
  if (rows.length === 1) {
    const row = rows[0]
    return [
      'Hola {nombre},',
      '',
      `Te recordamos que la cuenta de {socio} registra ${row.cuotas_vencidas} ${row.cuotas_vencidas === 1 ? 'cuota vencida' : 'cuotas vencidas'} con el club por un total de ${formatAmount(row.monto_adeudado)}.`,
      'Podés regularizar tu situación o consultar planes de pago en la secretaría del club.',
    ].join('\n')
  }
  return [
    'Hola {nombre},',
    '',
    'Te escribimos desde el club para recordarte que la cuenta de {socio} registra cuotas vencidas pendientes de regularización.',
    'Por favor, acercate a la secretaría del club o respondé este mensaje para consultar tu saldo y medios de pago.',
  ].join('\n')
}

function uniqueRecipients(rows) {
  const recipients = new Map()
  rows.forEach((row) => {
    if (!recipients.has(row.socio_id)) recipients.set(row.socio_id, { socioId: row.socio_id, name: `${row.apellido}, ${row.nombre}` })
  })
  return [...recipients.values()].sort((a, b) => a.name.localeCompare(b.name, 'es'))
}

function NotifyMorosidadModal({ rows, onClose, onSent }) {
  const recipients = useMemo(() => uniqueRecipients(rows), [rows])

  return (
    <NotifyEmailDialog
      title="Notificar deuda por email"
      recipients={recipients}
      emptyText="No hay socios seleccionados."
      defaultSubject="Aviso de deuda pendiente"
      defaultMessage={defaultMessage(rows)}
      onClose={onClose}
      onSent={onSent}
    />
  )
}

export default NotifyMorosidadModal
