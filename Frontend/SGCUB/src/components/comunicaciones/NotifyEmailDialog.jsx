import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { Modal, TextInput, Textarea } from '@mantine/core'
import { getContactosMail, postEnviarNotificacion } from '../../api/comunicaciones'
import { SECONDARY_BUTTON_CLASS, SUBMIT_BUTTON_CLASS } from '../finanzas/formParts'
import { getErrorMessage } from '../personas/format'
import { LineSkeletons, SkeletonStatus } from '../shared/Skeleton'
import EmailPreview from './EmailPreview'
import { unknownVariablesError, useVariableInsertion } from './mailVariables'
import VariableButtons from './VariableButtons'
import { emailDetailPath } from './emailRoutes'
import MailDispatchNotice from './MailDispatchNotice'

const SUBJECT_MAX_LENGTH = 150
const MESSAGE_MAX_LENGTH = 500

const formatCount = (count) => count.toLocaleString('es-AR')
const plural = (count, singular, pluralForm) => `${formatCount(count)} ${count === 1 ? singular : pluralForm}`
const viaRelative = (destinatario = '') => /\((Responsable|Contacto) de /.test(destinatario)

function validate(subject, message) {
  const errors = {}
  if (!subject.trim()) errors.subject = 'Ingresá el asunto.'
  else if (subject.length > SUBJECT_MAX_LENGTH) errors.subject = `El asunto no puede superar los ${SUBJECT_MAX_LENGTH} caracteres.`
  if (!message.trim()) errors.message = 'Ingresá el mensaje.'
  else if (message.length > MESSAGE_MAX_LENGTH) errors.message = `El mensaje no puede superar los ${MESSAGE_MAX_LENGTH} caracteres.`
  if (!errors.subject && unknownVariablesError(subject)) errors.subject = unknownVariablesError(subject)
  if (!errors.message && unknownVariablesError(message)) errors.message = unknownVariablesError(message)
  return errors
}

function RecipientList({ recipients }) {
  return (
    <ul className="max-h-48 overflow-y-auto divide-y divide-outline-variant/20">
      {recipients.map((recipient) => (
        <li key={recipient.socioId} className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5 px-3 py-2 text-sm">
          <span className="font-medium text-on-surface">{recipient.name}</span>
          {recipient.email && (
            <span className="min-w-0 truncate text-on-surface-variant">
              {recipient.email}
              {recipient.viaRelative && ' · al responsable'}
            </span>
          )}
          {recipient.reason && <span className="text-on-surface-variant">{recipient.reason}</span>}
        </li>
      ))}
    </ul>
  )
}

function RecipientSection({ id, icon, iconClass, title, toneClass, recipients }) {
  const [expanded, setExpanded] = useState(false)
  const listId = `${id}-list`
  return (
    <div className="rounded border border-outline-variant/30">
      <button
        type="button"
        onClick={() => setExpanded((current) => !current)}
        aria-expanded={expanded}
        aria-controls={listId}
        className={`w-full flex items-center gap-2 px-3 py-2.5 text-left text-base font-semibold rounded cursor-pointer hover:bg-surface-container-low transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/60 ${toneClass}`}
      >
        <span className={`material-symbols-outlined shrink-0 ${iconClass}`} style={{ fontSize: 20 }} aria-hidden="true">{icon}</span>
        <span className="flex-1">{title}</span>
        <span className={`material-symbols-outlined text-outline transition-transform motion-reduce:transition-none ${expanded ? 'rotate-180' : ''}`} style={{ fontSize: 20 }} aria-hidden="true">expand_more</span>
      </button>
      {expanded && (
        <div id={listId} className="border-t border-outline-variant/30">
          <RecipientList recipients={recipients} />
        </div>
      )}
    </div>
  )
}

function SentResult({ count, notificationId, onClose }) {
  return (
    <>
      <p className="flex items-start gap-2 text-base text-on-surface">
        <span className="material-symbols-outlined text-primary shrink-0" style={{ fontSize: 20 }} aria-hidden="true">schedule</span>
        <span>
          El aviso para <strong>{plural(count, 'socio', 'socios')}</strong> quedó en cola. Podés seguir el avance en el{' '}
          <Link to={emailDetailPath(notificationId)} className="font-semibold text-primary hover:underline">detalle del envío</Link>.
        </span>
      </p>
      <div className="flex justify-end pt-6">
        <button type="button" onClick={onClose} className={`${SUBMIT_BUTTON_CLASS} justify-center max-sm:w-full`}>Cerrar</button>
      </div>
    </>
  )
}

function useMailContacts(socioIds) {
  const [contacts, setContacts] = useState(null)
  const [error, setError] = useState('')
  const key = socioIds.join(',')

  const load = useCallback(() => {
    let active = true
    setError('')
    setContacts(null)
    if (!key) {
      setContacts(new Map())
      return () => {}
    }
    getContactosMail(key.split(','))
      .then((data) => active && setContacts(new Map(data.map((contact) => [String(contact.socio_id), contact]))))
      .catch(() => active && setError('No pudimos revisar los emails de los destinatarios.'))
    return () => {
      active = false
    }
  }, [key])

  useEffect(() => load(), [load])

  return { contacts, error, retry: load }
}

export default function NotifyEmailDialog({
  title = 'Notificar por email',
  recipients,
  notes = [],
  emptyText = 'No hay socios para notificar.',
  defaultSubject,
  defaultMessage,
  onClose,
  onSent,
}) {
  const socioIds = useMemo(() => recipients.map((recipient) => String(recipient.socioId)), [recipients])
  const { contacts, error: contactsError, retry } = useMailContacts(socioIds)
  const [subject, setSubject] = useState(defaultSubject)
  const [message, setMessage] = useState(defaultMessage)
  const [errors, setErrors] = useState({})
  const [sending, setSending] = useState(false)
  const [requestError, setRequestError] = useState('')
  const [sent, setSent] = useState(null)
  const [previewing, setPreviewing] = useState(false)
  const { bind, insert } = useVariableInsertion({ subject: [subject, setSubject], message: [message, setMessage] }, 'message')

  const { reachable, excluded } = useMemo(() => {
    const result = { reachable: [], excluded: [] }
    if (!contacts) return result
    recipients.forEach((recipient) => {
      const contact = contacts.get(String(recipient.socioId))
      if (contact?.email) {
        result.reachable.push({ ...recipient, email: contact.email, viaRelative: viaRelative(contact.destinatario) })
      } else {
        result.excluded.push({ ...recipient, reason: contact?.motivo || 'Sin email cargado' })
      }
    })
    return result
  }, [contacts, recipients])

  const close = () => !sending && onClose()

  const send = async (event) => {
    event.preventDefault()
    const nextErrors = validate(subject, message)
    setErrors(nextErrors)
    if (Object.keys(nextErrors).length > 0) {
      setPreviewing(false)
      return
    }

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
      onSent?.()
    } catch (error) {
      setRequestError(getErrorMessage(error, 'No se pudo enviar la notificación.'))
    } finally {
      setSending(false)
    }
  }

  const recipientsBlock = () => {
    if (contactsError) {
      return (
        <p role="alert" className="flex flex-wrap items-center gap-x-3 gap-y-1 text-base text-error">
          {contactsError}
          <button type="button" onClick={retry} className="font-semibold text-primary hover:underline cursor-pointer">Reintentar</button>
        </p>
      )
    }
    if (!contacts) {
      return (
        <SkeletonStatus label="Revisando los emails de los destinatarios..." className="flex flex-col gap-2">
          <LineSkeletons count={2} className="flex flex-col gap-2" />
        </SkeletonStatus>
      )
    }
    return (
      <>
        {reachable.length > 0 ? (
          <RecipientSection
            id="notify-email-recipients"
            icon="mail"
            iconClass="text-primary"
            title={plural(reachable.length, 'destinatario', 'destinatarios')}
            toneClass="text-on-surface"
            recipients={reachable}
          />
        ) : (
          <p className="text-base text-on-surface-variant">{recipients.length === 0 ? emptyText : 'Ninguno de los socios tiene un email donde avisarle.'}</p>
        )}
        {notes.map((note) => (
          <p key={note} className="flex items-start gap-2 px-3 py-2.5 rounded border border-outline-variant/30 text-base text-on-surface-variant">
            <span className="material-symbols-outlined shrink-0 text-emerald-700" style={{ fontSize: 20 }} aria-hidden="true">check_circle</span>
            {note}
          </p>
        ))}
        {excluded.length > 0 && (
          <RecipientSection
            id="notify-email-excluded"
            icon="warning"
            iconClass="text-amber-700"
            title={`${plural(excluded.length, 'socio', 'socios')} sin email: no ${excluded.length === 1 ? 'recibirá' : 'recibirán'} el aviso`}
            toneClass="text-on-surface"
            recipients={excluded}
          />
        )}
      </>
    )
  }

  return (
    <Modal opened onClose={close} title={title} size="lg" centered>
      {sent ? (
        <SentResult count={sent.count} notificationId={sent.notificationId} onClose={onClose} />
      ) : (
        <form onSubmit={send} noValidate>
          <div className="flex flex-col gap-4">
            <div className="flex flex-col gap-2">{recipientsBlock()}</div>

            {previewing ? (
              <EmailPreview
                asunto={subject.trim()}
                cuerpo={message.trim()}
                sample={reachable[0] ? { socioId: reachable[0].socioId, name: reachable[0].name } : null}
              />
            ) : (
              <>
                <TextInput
                  {...bind('subject')}
                  label="Asunto"
                  required
                  value={subject}
                  onChange={(event) => setSubject(event.currentTarget.value)}
                  error={errors.subject}
                  maxLength={SUBJECT_MAX_LENGTH}
                  disabled={sending}
                />
                <Textarea
                  {...bind('message')}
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
                <VariableButtons onInsert={insert} disabled={sending} />
              </>
            )}

            <MailDispatchNotice count={reachable.length} />

            {requestError && <p className="text-base text-error" role="alert">{requestError}</p>}
          </div>

          <div className="flex flex-col-reverse sm:flex-row sm:items-center gap-2 pt-6">
            <button
              type="button"
              onClick={() => setPreviewing((current) => !current)}
              disabled={sending}
              className={`${SECONDARY_BUTTON_CLASS} justify-center sm:mr-auto`}
            >
              <span className="material-symbols-outlined text-[20px]" aria-hidden="true">{previewing ? 'edit' : 'visibility'}</span>
              {previewing ? 'Volver a editar' : 'Ver cómo llega'}
            </button>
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
