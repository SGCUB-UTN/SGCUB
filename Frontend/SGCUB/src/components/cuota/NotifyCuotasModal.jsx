import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { Modal, TextInput, Textarea } from '@mantine/core'
import { SECONDARY_BUTTON_CLASS, SUBMIT_BUTTON_CLASS } from '../finanzas/formParts'
import { postEnviarNotificacion } from '../../api/comunicaciones'
import MailDispatchNotice from '../comunicaciones/MailDispatchNotice'
import { getErrorMessage } from '../personas/format'
import { formatPeriod } from '../shared/periodFormat'
import { formatCount, memberName } from './cuotaPeriod'

const SUBJECT_MAX_LENGTH = 150
const MESSAGE_MAX_LENGTH = 500

const plural = (count, singular, pluralForm) => `${formatCount(count)} ${count === 1 ? singular : pluralForm}`

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/

const hasEmail = (recipient) => EMAIL_PATTERN.test(recipient.email)

const defaultSubject = (period) => `Cuota de ${formatPeriod(period)}`

const defaultMessage = (period) => [
  'Hola,',
  '',
  `Te escribimos para recordarte la cuota de ${formatPeriod(period)}. Si ya la abonaste, por favor desestimá este mensaje.`,
].join('\n')

function uniqueRecipients(rows) {
  const recipients = new Map()
  rows.forEach((row) => {
    if (!recipients.has(row.socio_id)) {
      recipients.set(row.socio_id, { socioId: row.socio_id, name: memberName(row), email: (row.email ?? '').trim() })
    }
  })
  return [...recipients.values()].sort((a, b) => a.name.localeCompare(b.name, 'es'))
}

function RecipientList({ recipients, showEmail }) {
  return (
    <ul className="max-h-48 overflow-y-auto divide-y divide-outline-variant/20">
      {recipients.map((recipient) => (
        <li key={recipient.socioId} className="flex items-center justify-between gap-3 px-3 py-2 text-sm">
          <span className="font-medium text-on-surface truncate">{recipient.name}</span>
          {showEmail && <span className="text-on-surface-variant truncate">{recipient.email}</span>}
        </li>
      ))}
    </ul>
  )
}

function RecipientSection({ id, icon, iconClass = '', title, toneClass, recipients, showEmail }) {
  const [expanded, setExpanded] = useState(false)
  const listId = `${id}-list`
  return (
    <div className="rounded border border-outline-variant/30">
      <button
        type="button"
        onClick={() => setExpanded((current) => !current)}
        aria-expanded={expanded}
        aria-controls={listId}
        className={`w-full flex items-center gap-2 px-3 py-2.5 text-left text-sm font-semibold rounded cursor-pointer hover:bg-surface-container-low transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/60 ${toneClass}`}
      >
        <span className={`material-symbols-outlined shrink-0 ${iconClass}`} style={{ fontSize: 20 }} aria-hidden="true">{icon}</span>
        <span className="flex-1">{title}</span>
        <span className={`material-symbols-outlined text-outline transition-transform ${expanded ? 'rotate-180' : ''}`} style={{ fontSize: 20 }} aria-hidden="true">expand_more</span>
      </button>
      {expanded && (
        <div id={listId} className="border-t border-outline-variant/30">
          <RecipientList recipients={recipients} showEmail={showEmail} />
        </div>
      )}
    </div>
  )
}

function validate(subject, message) {
  const errors = {}
  if (!subject.trim()) errors.subject = 'Ingresá el asunto.'
  else if (subject.length > SUBJECT_MAX_LENGTH) errors.subject = `El asunto no puede superar los ${SUBJECT_MAX_LENGTH} caracteres.`
  if (!message.trim()) errors.message = 'Ingresá el mensaje.'
  else if (message.length > MESSAGE_MAX_LENGTH) errors.message = `El mensaje no puede superar los ${MESSAGE_MAX_LENGTH} caracteres.`
  return errors
}

function SentResult({ count, notificationId, onClose }) {
  return (
    <>
      <p className="flex items-start gap-2 text-base text-on-surface">
        <span className="material-symbols-outlined text-primary shrink-0" style={{ fontSize: 20 }} aria-hidden="true">schedule</span>
        <span>
          El aviso para <strong>{plural(count, 'socio', 'socios')}</strong> quedó en cola.
          Los mails salen de a tandas según el cupo diario de Gmail. Podés seguir el avance en el{' '}
          <Link to={`/comunicaciones/${notificationId}`} className="font-semibold text-primary hover:underline">detalle del envío</Link>.
        </span>
      </p>
      <div className="flex justify-end pt-6">
        <button type="button" onClick={onClose} className={`${SUBMIT_BUTTON_CLASS} justify-center max-sm:w-full`}>Cerrar</button>
      </div>
    </>
  )
}

function NotifyCuotasModal({ opened, rows, period, onClose, onSent }) {
  const unpaidRows = useMemo(() => rows.filter((row) => !row.paid), [rows])
  const paidCount = rows.length - unpaidRows.length
  const recipients = useMemo(() => uniqueRecipients(unpaidRows), [unpaidRows])
  const reachable = recipients.filter(hasEmail)
  const excluded = recipients.filter((recipient) => !hasEmail(recipient))
  const [subject, setSubject] = useState(() => defaultSubject(period))
  const [message, setMessage] = useState(() => defaultMessage(period))
  const [errors, setErrors] = useState({})
  const [sending, setSending] = useState(false)
  const [requestError, setRequestError] = useState('')
  const [sent, setSent] = useState(null)

  const close = () => !sending && onClose()

  const send = async (event) => {
    event.preventDefault()
    const nextErrors = validate(subject, message)
    setErrors(nextErrors)
    if (Object.keys(nextErrors).length > 0) return

    setSending(true)
    setRequestError('')
    try {
      const created = await postEnviarNotificacion({
        titulo: subject.trim(),
        asunto: subject.trim(),
        contenido: message.trim(),
        envios: reachable.map((recipient) => ({ socio: recipient.socioId, canal: 'MAIL', estado: 'PROGRAMADA' })),
      })
      setSent({ count: reachable.length, notificationId: created.id })
      onSent()
    } catch (error) {
      setRequestError(getErrorMessage(error, 'No se pudo enviar la notificación.'))
    } finally {
      setSending(false)
    }
  }

  return (
    <Modal opened={opened} onClose={close} title="Notificar por email" size="lg" centered>
      {sent ? (
        <SentResult count={sent.count} notificationId={sent.notificationId} onClose={onClose} />
      ) : (
        <form onSubmit={send} noValidate>
          <div className="flex flex-col gap-4">
            <div className="flex flex-col gap-2">
              {reachable.length > 0 ? (
                <RecipientSection
                  id="notify-recipients"
                  icon="mail"
                  title={plural(reachable.length, 'destinatario', 'destinatarios')}
                  iconClass="text-primary"
                  toneClass="text-on-surface"
                  recipients={reachable}
                  showEmail
                />
              ) : (
                <p className="text-base text-on-surface-variant">{unpaidRows.length === 0 ? 'No hay cuotas impagas para notificar.' : 'Ninguno de los socios tiene email cargado.'}</p>
              )}
              {paidCount > 0 && (
                <p className="flex items-start gap-2 px-3 py-2.5 rounded border border-outline-variant/30 text-sm text-on-surface-variant">
                  <span className="material-symbols-outlined shrink-0 text-emerald-700" style={{ fontSize: 20 }} aria-hidden="true">check_circle</span>
                  {paidCount === 1
                    ? '1 cuota seleccionada ya está paga: no se notifica.'
                    : `${formatCount(paidCount)} cuotas seleccionadas ya están pagas: no se notifican.`}
                </p>
              )}
              {excluded.length > 0 && (
                <RecipientSection
                  id="notify-excluded"
                  icon="warning"
                  title={`${plural(excluded.length, 'socio', 'socios')} sin email: no ${excluded.length === 1 ? 'recibirá' : 'recibirán'} la notificación`}
                  toneClass="text-amber-800"
                  recipients={excluded}
                />
              )}
            </div>

            <TextInput
              label="Asunto"
              required
              value={subject}
              onChange={(event) => setSubject(event.currentTarget.value)}
              error={errors.subject}
              maxLength={SUBJECT_MAX_LENGTH}
              disabled={sending}
            />
            <Textarea
              label="Mensaje"
              required
              autosize
              minRows={6}
              value={message}
              onChange={(event) => setMessage(event.currentTarget.value)}
              error={errors.message}
              maxLength={MESSAGE_MAX_LENGTH}
              description={`${formatCount(message.length)} / ${formatCount(MESSAGE_MAX_LENGTH)} caracteres`}
              disabled={sending}
            />

            <MailDispatchNotice count={reachable.length} />

            {requestError && <p className="text-base text-error" role="alert">{requestError}</p>}
          </div>

          <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2 pt-6">
            <button type="button" onClick={close} disabled={sending} className={`${SECONDARY_BUTTON_CLASS} justify-center`}>
              Cancelar
            </button>
            <button type="submit" disabled={sending || reachable.length === 0} className={`${SUBMIT_BUTTON_CLASS} justify-center`}>
              <span className="material-symbols-outlined text-[20px]" aria-hidden="true">send</span>
              {sending ? 'Enviando...' : `Enviar a ${plural(reachable.length, 'socio', 'socios')}`}
            </button>
          </div>
        </form>
      )}
    </Modal>
  )
}

export default NotifyCuotasModal
