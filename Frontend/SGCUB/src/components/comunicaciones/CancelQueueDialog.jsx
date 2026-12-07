import { useState } from 'react'
import { Modal } from '@mantine/core'
import { postCancelarColaNotificacion } from '../../api/comunicaciones'
import useToast from '../../hooks/useToast'
import { DANGER_BUTTON_CLASS, SECONDARY_BUTTON_CLASS } from '../finanzas/formParts'
import { getErrorMessage } from '../personas/format'

const emailCount = (count) => (count === 1 ? '1 email' : `${count.toLocaleString('es-AR')} emails`)

function Description({ target }) {
  if (target.envio) {
    const { socio_nombre: name, destinatario_contacto: email } = target.envio
    return (
      <p className="text-base text-on-surface">
        No se le va a enviar este comunicado a <strong>{name || 'este destinatario'}</strong>
        {email ? ` (${email})` : ''}. El resto de los destinatarios sigue en cola.
      </p>
    )
  }
  return (
    <p className="text-base text-on-surface">
      Se cancelan <strong>{emailCount(target.count)}</strong> de “{target.subject}” que todavía no salieron. Los que ya se enviaron no cambian.
    </p>
  )
}

export default function CancelQueueDialog({ target, onClose, onCancelled, onStale }) {
  const { showToast } = useToast()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const close = () => !busy && onClose()

  const confirm = async () => {
    setBusy(true)
    setError('')
    try {
      const result = await postCancelarColaNotificacion(target.notificationId, target.envio ? [target.envio.id] : undefined)
      showToast({
        tone: 'success',
        title: result.cancelados === 1 ? 'Se canceló 1 email' : `Se cancelaron ${emailCount(result.cancelados)}`,
        description: 'No se van a enviar.',
      })
      onCancelled(result.notificacion)
      onClose()
    } catch (requestError) {
      if (requestError?.response?.status === 409) {
        showToast({ tone: 'info', title: 'No quedaba nada para cancelar', description: getErrorMessage(requestError, '') })
        onStale?.()
        onClose()
        return
      }
      setError(getErrorMessage(requestError, 'No se pudieron cancelar los emails. Probá de nuevo.'))
      setBusy(false)
    }
  }

  return (
    <Modal opened onClose={close} title={target.envio ? 'Cancelar el email' : 'Cancelar emails en cola'} centered>
      <div className="flex flex-col gap-3">
        <Description target={target} />
        <p className="text-base text-on-surface-variant">
          No se puede deshacer: para volver a avisarles hay que hacer un envío nuevo.
        </p>
        {error && <p role="alert" className="text-base text-error">{error}</p>}
      </div>
      <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2 pt-6">
        <button type="button" onClick={close} disabled={busy} className={`${SECONDARY_BUTTON_CLASS} justify-center`}>
          Volver
        </button>
        <button type="button" onClick={confirm} disabled={busy} className={`${DANGER_BUTTON_CLASS} justify-center`}>
          <span className="material-symbols-outlined text-[20px]" aria-hidden="true">cancel_schedule_send</span>
          {busy ? 'Cancelando...' : target.envio ? 'Cancelar el email' : `Cancelar ${emailCount(target.count)}`}
        </button>
      </div>
    </Modal>
  )
}
