import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Modal } from '@mantine/core'
import { useMediaQuery } from '@mantine/hooks'
import { getHistorialAuditoria } from '../../api/auditoria'
import { formatNumber } from '../personas/format'
import LoadErrorBanner from '../shared/LoadErrorBanner'
import { ListSkeleton } from '../shared/Skeleton'
import { ROW_LINK_CLASS } from '../shared/rowLink'
import { TONOS_BADGE } from '../shared/statusTones'
import { actionIcon, consequencesText, entityText, formatFullDate } from './auditFormat'
import { Amount, ChangesTable, ConsequenceList, People } from './AuditParts'

const MODAL_Z_INDEX = 300

const errorMessage = (requestError) => requestError.response?.data?.detail || 'No se pudo cargar el historial.'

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

function Step({ evento, last }) {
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
        {evento.consecuencias.length > 0 && (
          <details className="group">
            <summary className="inline-flex items-center gap-1.5 text-base font-medium text-primary cursor-pointer rounded-sm select-none focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/60">
              <span className="material-symbols-outlined transition-transform group-open:rotate-90" style={{ fontSize: 20 }} aria-hidden="true">chevron_right</span>
              {consequencesText(evento.consecuencias.length)}
            </summary>
            <div className="mt-2">
              <ConsequenceList eventos={evento.consecuencias} />
            </div>
          </details>
        )}
      </div>
    </li>
  )
}

function Summary({ historial }) {
  const { socio, eventos } = historial
  const latest = eventos[eventos.length - 1]
  return (
    <dl className="grid grid-cols-1 sm:grid-cols-3 gap-x-6 gap-y-3 pb-5 mb-6 border-b border-outline-variant/30">
      <div className="min-w-0">
        <dt className="text-sm text-on-surface-variant">Socio</dt>
        <dd className="text-base font-medium text-on-surface">
          {socio ? (
            <span className="flex flex-col">
              <Link to={`/padron/socios/${socio.id}`} className={`text-primary ${ROW_LINK_CLASS}`}>{socio.nombre}</Link>
              <span className="text-sm font-normal text-on-surface-variant">Socio {formatNumber(socio.numero)}</span>
            </span>
          ) : '—'}
        </dd>
      </div>
      <div className="min-w-0">
        <dt className="text-sm text-on-surface-variant">Último movimiento</dt>
        <dd className="text-base font-medium text-on-surface">{latest.accion_nombre}</dd>
      </div>
      <div className="min-w-0">
        <dt className="text-sm text-on-surface-variant">Pasos registrados</dt>
        <dd className="text-base font-medium text-on-surface tabular-nums">{eventos.length}</dd>
      </div>
    </dl>
  )
}

function HistoryContent({ entidad }) {
  const [state, setState] = useState({ historial: null, error: '' })
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    let active = true
    getHistorialAuditoria(entidad)
      .then((historial) => active && setState({ historial, error: '' }))
      .catch((requestError) => active && setState({ historial: null, error: errorMessage(requestError) }))
    return () => { active = false }
  }, [entidad, attempt])

  const retry = () => {
    setState({ historial: null, error: '' })
    setAttempt((current) => current + 1)
  }

  if (state.error) return <LoadErrorBanner message={state.error} onRetry={retry} />
  if (!state.historial) return <ListSkeleton label="Cargando el historial..." rows={4} avatar />

  const { eventos } = state.historial
  return (
    <div>
      <Summary historial={state.historial} />
      <ol aria-label="Pasos de la transacción, del más antiguo al más reciente">
        {eventos.map((evento, index) => (
          <Step key={evento.evento_id} evento={evento} last={index === eventos.length - 1} />
        ))}
      </ol>
    </div>
  )
}

export default function AuditHistoryModal({ entidad, opened, onClose }) {
  const isMobile = useMediaQuery('(max-width: 640px)')
  return (
    <Modal
      opened={opened}
      onClose={onClose}
      title={<span className="text-lg font-semibold text-on-surface">Historial de {entityText(entidad)}</span>}
      styles={{ title: { flex: 1, minWidth: 0 } }}
      size="min(760px, 95vw)"
      fullScreen={isMobile}
      centered
      padding="lg"
      zIndex={MODAL_Z_INDEX}
      closeButtonProps={{ 'aria-label': 'Cerrar el historial' }}
    >
      {opened && <HistoryContent entidad={entidad} />}
    </Modal>
  )
}
