import { useEffect, useRef, useState } from 'react'
import { Modal, Text } from '@mantine/core'
import { getConfiguracionGeneral } from '../../api/configuracion'
import { downloadPlantillaPdf, getPlantillaDestinatario, getPlantillaImagenBlob, getPlantillaPdfBlob } from '../../api/documentacion'
import { buildDocumentWhatsAppMessage, copyReceiptBlobToClipboard, openWhatsAppChat } from '../../utils/whatsapp'
import { WhatsAppIcon } from '../finanzas/WhatsAppComprobanteButton'
import WhatsAppRecipientMenu from '../shared/WhatsAppRecipientMenu'
import { whatsAppRecipients } from '../../utils/whatsappRecipients'
import { getErrorMessage } from '../personas/format'
import { PrimaryButton, SecondaryButton } from '../personas/tabs/parts'

const FULL = 'completo'
const STUB = 'talon'

const NOTICE_CLASSES = {
  success: 'border-emerald-200 bg-emerald-50 text-emerald-900',
  info: 'border-sky-200 bg-sky-50 text-sky-900',
  error: 'border-red-200 bg-red-50 text-red-900',
}

const readError = async (requestError, fallback) => {
  const data = requestError.response?.data
  if (data instanceof Blob) {
    try {
      return JSON.parse(await data.text()).detail || fallback
    } catch {
      return fallback
    }
  }
  return getErrorMessage(requestError, fallback)
}

const hasPhone = (phone) => String(phone ?? '').replace(/\D/g, '').length >= 6

const removeFrame = (frame) => {
  if (!frame) return
  URL.revokeObjectURL(frame.src)
  frame.remove()
}

function usePdfPrinter() {
  const frameRef = useRef(null)
  useEffect(() => () => removeFrame(frameRef.current), [])

  return (blob) => new Promise((resolve, reject) => {
    removeFrame(frameRef.current)
    const frame = document.createElement('iframe')
    frame.title = 'Impresión del documento'
    Object.assign(frame.style, { position: 'fixed', right: '0', bottom: '0', width: '1px', height: '1px', border: '0', opacity: '0', pointerEvents: 'none' })
    frame.onload = () => {
      try {
        frame.contentWindow.focus()
        frame.contentWindow.print()
        resolve()
      } catch (printError) {
        reject(printError)
      }
    }
    frame.src = URL.createObjectURL(blob)
    document.body.appendChild(frame)
    frameRef.current = frame
  })
}

const recipientsOf = (destinatario) => whatsAppRecipients({
  name: destinatario.persona_nombre ?? destinatario.nombre,
  phone: destinatario.telefono_propio ?? destinatario.telefono,
  minor: Boolean(destinatario.menor),
  contacts: destinatario.contactos ?? [],
})

function RecipientLine({ recipients }) {
  if (recipients.length > 1) {
    return <p className="text-sm text-on-surface-variant">Es menor y tiene {recipients.length} familiares cargados: al enviarlo por WhatsApp elegís a cuál.</p>
  }
  const [recipient] = recipients
  if (!hasPhone(recipient.phone)) {
    return <p className="text-sm text-on-surface-variant">{recipient.name} no tiene un teléfono cargado para enviarlo por WhatsApp.</p>
  }
  return (
    <p className="text-sm text-on-surface-variant">
      WhatsApp a <span className="font-semibold text-on-surface">{recipient.name}</span>
      {recipient.detail && ` (${recipient.detail})`} · {recipient.phone}
    </p>
  )
}

function SignersSelector({ guardians, selectedIds, onChange, disabled }) {
  if (guardians.length < 2) return null
  const allSelected = selectedIds.length === guardians.length

  const toggle = (id) => {
    const isSelected = selectedIds.includes(id)
    if (isSelected && selectedIds.length <= 1) return
    const next = isSelected
      ? selectedIds.filter((item) => item !== id)
      : guardians.map((g) => g.id).filter((gId) => gId === id || selectedIds.includes(gId))
    onChange(next)
  }

  return (
    <div className="flex flex-wrap items-center gap-2 rounded-lg border border-outline-variant/30 bg-surface-container-low/60 px-3 py-2">
      <span className="text-sm font-medium text-on-surface-variant">Firman:</span>
      {guardians.map((guardian) => {
        const checked = selectedIds.includes(guardian.id)
        const onlyOneLeft = checked && selectedIds.length === 1
        return (
          <label
            key={guardian.id}
            title={onlyOneLeft ? 'Debe firmar al menos un responsable legal' : undefined}
            className={`inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1 text-sm font-medium transition-colors select-none ${
              checked
                ? 'border-primary/40 bg-primary/10 text-primary'
                : 'border-outline-variant/40 bg-surface-container-lowest text-on-surface-variant hover:bg-surface-container'
            } ${disabled || onlyOneLeft ? 'cursor-default' : 'cursor-pointer'}`}
          >
            <input
              type="checkbox"
              checked={checked}
              disabled={disabled || onlyOneLeft}
              onChange={() => toggle(guardian.id)}
              className="accent-primary cursor-pointer disabled:cursor-default"
            />
            <span>{guardian.nombre}</span>
            {guardian.relacion && <span className="text-xs opacity-75">({guardian.relacion})</span>}
          </label>
        )
      })}
      {!allSelected && (
        <button
          type="button"
          onClick={() => onChange(guardians.map((g) => g.id))}
          disabled={disabled}
          className="ml-auto text-sm font-semibold text-primary hover:underline cursor-pointer disabled:opacity-50"
        >
          Todos
        </button>
      )}
    </div>
  )
}

function TemplateDocumentView({ tipo, personaId, onUpload }) {
  const [pdf, setPdf] = useState(null)
  const [recipient, setRecipient] = useState(null)
  const [selectedGuardianIds, setSelectedGuardianIds] = useState([])
  const [clubName, setClubName] = useState('')
  const [loadError, setLoadError] = useState('')
  const [busy, setBusy] = useState('')
  const [notice, setNotice] = useState(null)
  const print = usePdfPrinter()
  const tipoId = tipo.id_tipo_documento

  useEffect(() => {
    let active = true
    let url = null
    Promise.all([
      getPlantillaPdfBlob(tipoId, personaId, FULL),
      getPlantillaDestinatario(tipoId, personaId),
      getConfiguracionGeneral().catch(() => null),
    ])
      .then(([blob, destinatario, configuracion]) => {
        if (!active) return
        url = URL.createObjectURL(blob)
        setPdf({ blob, url })
        setRecipient(destinatario)
        setSelectedGuardianIds((destinatario?.responsables_legales ?? []).map((item) => item.id))
        setClubName(configuracion?.club_nombre ?? '')
      })
      .catch(async (requestError) => {
        const message = await readError(requestError, 'No se pudo generar el documento.')
        if (active) setLoadError(message)
      })
    return () => {
      active = false
      if (url) URL.revokeObjectURL(url)
    }
  }, [tipoId, personaId])

  if (loadError) return <p className={`rounded-lg border px-4 py-3 text-base ${NOTICE_CLASSES.error}`} role="alert">{loadError}</p>
  if (!pdf) return <p className="py-16 text-center text-sm text-on-surface-variant">Generando documento...</p>

  const legalGuardians = recipient?.responsables_legales ?? []
  const signersParam = legalGuardians.length >= 2 ? selectedGuardianIds : undefined

  const handleSignersChange = async (nextIds) => {
    setSelectedGuardianIds(nextIds)
    setBusy('signers')
    setNotice(null)
    try {
      const blob = await getPlantillaPdfBlob(tipoId, personaId, FULL, nextIds)
      const nextUrl = URL.createObjectURL(blob)
      setPdf((current) => {
        if (current?.url) URL.revokeObjectURL(current.url)
        return { blob, url: nextUrl }
      })
    } catch (requestError) {
      setNotice({ tone: 'error', text: await readError(requestError, 'No se pudo actualizar el documento.') })
    } finally {
      setBusy('')
    }
  }

  const run = async (key, action, fallback) => {
    setBusy(key)
    setNotice(null)
    try {
      await action()
    } catch (requestError) {
      setNotice({ tone: 'error', text: await readError(requestError, fallback) })
    } finally {
      setBusy('')
    }
  }

  const printFull = () => run('print-full', () => print(pdf.blob), 'No se pudo imprimir el documento.')
  const printStub = () => run('print-stub', async () => print(await getPlantillaPdfBlob(tipoId, personaId, STUB, signersParam)), 'No se pudo imprimir el talón.')
  const download = () => run('download', () => downloadPlantillaPdf(tipoId, personaId, FULL, signersParam), 'No se pudo descargar el documento.')

  const sendWhatsApp = (target) => run('whatsapp', async () => {
    try {
      await copyReceiptBlobToClipboard(await getPlantillaImagenBlob(tipoId, personaId, signersParam))
      setNotice({ tone: 'success', text: 'Copiamos el documento como imagen. En WhatsApp presioná Ctrl + V para pegarlo en la conversación.' })
    } catch {
      await downloadPlantillaPdf(tipoId, personaId, FULL, signersParam)
      setNotice({ tone: 'info', text: 'Descargamos el PDF para que lo adjuntes en la conversación de WhatsApp.' })
    }
    openWhatsAppChat({ phone: target.phone, message: buildDocumentWhatsAppMessage({ clubNombre: clubName, documento: tipo.nombre }) })
  }, 'No se pudo preparar el envío por WhatsApp.')

  const recipients = recipientsOf(recipient)

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
        <div className="flex flex-wrap items-center gap-2">
          <SecondaryButton icon="print" onClick={printFull} disabled={Boolean(busy)}>Imprimir completo</SecondaryButton>
          <SecondaryButton icon="content_cut" onClick={printStub} disabled={Boolean(busy)}>{busy === 'print-stub' ? 'Preparando...' : 'Imprimir talón'}</SecondaryButton>
          <SecondaryButton icon="download" onClick={download} disabled={Boolean(busy)}>{busy === 'download' ? 'Descargando...' : 'Descargar PDF'}</SecondaryButton>
          <WhatsAppRecipientMenu recipients={recipients} onSend={sendWhatsApp}>
            {({ disabledReason, onClick, chooses }) => (
              <button
                type="button"
                onClick={onClick}
                disabled={Boolean(disabledReason) || Boolean(busy)}
                title={disabledReason || (chooses ? 'Elegir a qué familiar enviárselo' : 'Enviar por WhatsApp')}
                className="inline-flex h-10 items-center justify-center gap-2 rounded-lg bg-[#25D366] px-4 text-base font-semibold text-[#063a1c] shadow-sm transition-colors hover:bg-[#20ba5a] cursor-pointer disabled:cursor-not-allowed disabled:opacity-50"
              >
                <WhatsAppIcon className="h-4 w-4 shrink-0" />
                {busy === 'whatsapp' ? 'Preparando...' : 'WhatsApp'}
                {chooses && busy !== 'whatsapp' && <span className="material-symbols-outlined text-[18px]" aria-hidden="true">expand_more</span>}
              </button>
            )}
          </WhatsAppRecipientMenu>
        </div>
        <PrimaryButton icon="upload_file" onClick={() => onUpload(tipo)} disabled={Boolean(busy)}>Cargar firmado</PrimaryButton>
      </div>

      <SignersSelector
        guardians={legalGuardians}
        selectedIds={selectedGuardianIds}
        onChange={handleSignersChange}
        disabled={Boolean(busy)}
      />

      <RecipientLine recipients={recipients} />
      {notice && (
        <p className={`rounded-lg border px-4 py-3 text-sm ${NOTICE_CLASSES[notice.tone]}`} role={notice.tone === 'error' ? 'alert' : 'status'}>{notice.text}</p>
      )}

      <iframe title={tipo.nombre} src={pdf.url} className="h-[70vh] w-full rounded-lg border border-outline-variant/60 bg-surface-container-low" />
    </div>
  )
}

export default function DocumentTemplateModal({ tipo, personaId, onClose, onUpload }) {
  return (
    <Modal opened={Boolean(tipo)} onClose={onClose} centered size="72rem" title={<Text fw={700} size="xl">{tipo?.nombre}</Text>}>
      {tipo && <TemplateDocumentView key={tipo.id_tipo_documento} tipo={tipo} personaId={personaId} onUpload={onUpload} />}
    </Modal>
  )
}
