import { useEffect, useState } from 'react'
import { getEventoAuditoria } from '../../api/auditoria'
import { SecondaryButton } from '../personas/tabs/parts'
import { DetailList } from '../shared/ExpandableRow'
import { ListSkeleton } from '../shared/Skeleton'
import { formatPeriod } from '../shared/periodFormat'
import { LEAVE_TYPES, entityText, formatFullDate } from './auditFormat'
import AuditHistoryModal from './AuditHistoryModal'
import { Amount, ChangesTable, ConsequenceList, People, SUBHEADING_CLASS } from './AuditParts'

function Consequences({ eventoId, count }) {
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
      <h4 className={SUBHEADING_CLASS}>Qué hizo el sistema como consecuencia</h4>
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

export default function AuditEventDetail({ evento }) {
  const { detalle, entidad } = evento
  const hasPeople = evento.usuario || evento.autorizante
  const [historyOpen, setHistoryOpen] = useState(false)
  const hasHistory = Boolean(entidad && (entidad.id || entidad.etiqueta))
  return (
    <div className="flex flex-col gap-5">
      <DetailList
        items={[
          { label: 'Fecha y hora', value: formatFullDate(evento.fecha) },
          { label: 'Transacción', value: entityText(evento.entidad) },
          { label: 'Quién', value: hasPeople ? <People evento={evento} /> : 'Lo hizo el sistema' },
          { label: 'Monto', value: evento.monto !== null ? <Amount monto={evento.monto} /> : null },
          { label: 'Tipo de baja', value: LEAVE_TYPES[detalle?.tipo_baja] },
          { label: 'Cobra solo la cuota social desde', value: detalle?.cobro_social_desde ? formatPeriod(detalle.cobro_social_desde) : null },
          { label: 'Motivo', value: evento.motivo, wide: true },
        ]}
      />
      {evento.migrado && !evento.motivo && (
        <p className="text-base text-on-surface-variant">
          Registro anterior a la auditoría unificada: si hubo un motivo, figura en la descripción.
        </p>
      )}
      {evento.cambios?.length > 0 && <ChangesTable cambios={evento.cambios} />}
      {evento.consecuencias_count > 0 && <Consequences eventoId={evento.evento_id} count={evento.consecuencias_count} />}
      {hasHistory && (
        <div>
          <SecondaryButton icon="timeline" onClick={() => setHistoryOpen(true)}>
            Ver historial de {entityText(entidad)}
          </SecondaryButton>
          <AuditHistoryModal entidad={entidad} opened={historyOpen} onClose={() => setHistoryOpen(false)} />
        </div>
      )}
    </div>
  )
}
