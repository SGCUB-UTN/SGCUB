import { useEffect, useState } from 'react'
import { getEventoAuditoria } from '../../api/auditoria'
import { SecondaryButton } from '../personas/tabs/parts'
import { ListSkeleton } from '../shared/Skeleton'
import { TONOS_BADGE } from '../shared/statusTones'
import { actionIcon, consequencesText, formatFullDate } from './auditFormat'
import { Amount, ChangesTable, ConsequenceList, People, SUBHEADING_CLASS } from './AuditParts'
import ViewReceiptButton from './ViewReceiptButton'

export function ConsequencesLoader({ eventoId, count, title }) {
  const [state, setState] = useState({ eventos: null, error: false })
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    let active = true
    getEventoAuditoria(eventoId)
      .then((evento) => active && setState({ eventos: evento.consecuencias, error: false }))
      .catch(() => active && setState({ eventos: null, error: true }))
    return () => { active = false }
  }, [eventoId, attempt])

  const retry = () => {
    setState({ eventos: null, error: false })
    setAttempt((current) => current + 1)
  }

  return (
    <div className="flex flex-col gap-2">
      {title && <h4 className={SUBHEADING_CLASS}>{title}</h4>}
      {state.error ? (
        <div className="flex flex-wrap items-center gap-3" role="alert">
          <p className="text-base text-on-surface-variant">No se pudieron cargar los {count} cambios automáticos.</p>
          <SecondaryButton icon="refresh" onClick={retry}>Reintentar</SecondaryButton>
        </div>
      ) : !state.eventos ? (
        <ListSkeleton label="Cargando los cambios automáticos..." rows={Math.min(count, 3)} />
      ) : (
        <ConsequenceList eventos={state.eventos} />
      )}
    </div>
  )
}

function StepConsequences({ evento }) {
  const loaded = Array.isArray(evento.consecuencias)
  const count = loaded ? evento.consecuencias.length : evento.consecuencias_count
  const [open, setOpen] = useState(false)
  if (!count) return null
  return (
    <details className="group" onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary className="inline-flex items-center gap-1.5 text-base font-medium text-primary cursor-pointer rounded-sm select-none focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/60">
        <span className="material-symbols-outlined transition-transform group-open:rotate-90" style={{ fontSize: 20 }} aria-hidden="true">chevron_right</span>
        {consequencesText(count)}
      </summary>
      <div className="mt-2">
        {loaded ? <ConsequenceList eventos={evento.consecuencias} /> : open && <ConsequencesLoader eventoId={evento.evento_id} count={count} />}
      </div>
    </details>
  )
}

function StepMarker({ evento, last }) {
  return (
    <div className="relative flex justify-center" aria-hidden="true">
      <span className={`relative z-10 inline-flex items-center justify-center w-8 h-8 rounded-md ${TONOS_BADGE[evento.tono] ?? TONOS_BADGE.neutro}`}>
        <span className="material-symbols-outlined" style={{ fontSize: 18 }}>{actionIcon(evento.accion)}</span>
      </span>
      {!last && <span className="absolute top-9 -bottom-1 w-px bg-outline-variant/60" />}
    </div>
  )
}

function TimelineStep({ evento, last, extra }) {
  return (
    <li className={`grid grid-cols-[2rem_minmax(0,1fr)] gap-x-4 ${last ? '' : 'pb-7'}`}>
      <StepMarker evento={evento} last={last} />
      <div className="flex flex-col gap-2 min-w-0">
        <div className="flex flex-col">
          <p className="text-base text-on-surface-variant tabular-nums">{formatFullDate(evento.fecha)}</p>
          <h3 className="flex flex-wrap items-baseline gap-x-2 text-base font-semibold text-on-surface">
            {evento.accion_nombre}
            {evento.automatica && <span className="text-sm font-normal text-on-surface-variant">Automático</span>}
          </h3>
        </div>
        <p className="text-base text-on-surface break-words">{evento.descripcion}</p>
        <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-2 text-base">
          <People evento={evento} />
          {evento.monto !== null && <Amount monto={evento.monto} />}
        </div>
        {evento.motivo && (
          <p className="px-3 py-2 rounded-lg border border-outline-variant/30 bg-surface-container-low text-base text-on-surface break-words">
            <span className="text-on-surface-variant">Motivo: </span>{evento.motivo}
          </p>
        )}
        {evento.migrado && !evento.motivo && (
          <p className="text-base text-on-surface-variant">Registro anterior a la auditoría unificada: si hubo un motivo, figura en la descripción.</p>
        )}
        {evento.causa && (
          <p className="text-base text-on-surface-variant">
            Consecuencia de: <span className="text-on-surface">{evento.causa.accion_nombre}</span> · {evento.causa.descripcion}
          </p>
        )}
        {evento.cambios?.length > 0 && <ChangesTable cambios={evento.cambios} />}
        <StepConsequences evento={evento} />
        {(extra || evento.comprobante_id) && (
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
            {extra}
            <ViewReceiptButton comprobanteId={evento.comprobante_id} />
          </div>
        )}
      </div>
    </li>
  )
}

export default function AuditTimeline({ eventos, label, renderExtra }) {
  return (
    <ol aria-label={label}>
      {eventos.map((evento, index) => (
        <TimelineStep
          key={evento.evento_id}
          evento={evento}
          last={index === eventos.length - 1}
          extra={renderExtra?.(evento)}
        />
      ))}
    </ol>
  )
}
