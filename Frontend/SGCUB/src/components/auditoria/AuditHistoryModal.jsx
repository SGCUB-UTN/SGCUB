import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Modal } from '@mantine/core'
import { useMediaQuery } from '@mantine/hooks'
import { getHistorialAuditoria } from '../../api/auditoria'
import { formatNumber } from '../personas/format'
import LoadErrorBanner from '../shared/LoadErrorBanner'
import { ListSkeleton } from '../shared/Skeleton'
import { ROW_LINK_CLASS } from '../shared/rowLink'
import AuditTimeline from './AuditTimeline'
import { entityText } from './auditFormat'

const MODAL_Z_INDEX = 300

const errorMessage = (requestError) => requestError.response?.data?.detail || 'No se pudo cargar el historial.'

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
  const [state, setState] = useState({ historial: null, error: '', empty: false })
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    let active = true
    getHistorialAuditoria(entidad)
      .then((historial) => active && setState({ historial, error: '', empty: false }))
      .catch((requestError) => active && setState({
        historial: null,
        error: errorMessage(requestError),
        empty: requestError.response?.status === 404,
      }))
    return () => { active = false }
  }, [entidad, attempt])

  const retry = () => {
    setState({ historial: null, error: '', empty: false })
    setAttempt((current) => current + 1)
  }

  if (state.empty) {
    return (
      <p className="py-6 text-base text-on-surface-variant">
        Todavía no hay acciones registradas para esta transacción. Las anteriores a la auditoría unificada no figuran.
      </p>
    )
  }
  if (state.error) return <LoadErrorBanner message={state.error} onRetry={retry} />
  if (!state.historial) return <ListSkeleton label="Cargando el historial..." rows={4} avatar />

  const { eventos } = state.historial
  return (
    <div>
      <Summary historial={state.historial} />
      <AuditTimeline eventos={eventos} label="Pasos de la transacción, del más antiguo al más reciente" />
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
