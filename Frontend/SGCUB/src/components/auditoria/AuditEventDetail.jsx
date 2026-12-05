import { useEffect, useState } from 'react'
import { getEventoAuditoria } from '../../api/auditoria'
import { SecondaryButton } from '../personas/tabs/parts'
import { DetailList } from '../shared/ExpandableRow'
import { ListSkeleton } from '../shared/Skeleton'
import { formatPeriod } from '../shared/periodFormat'
import { LEAVE_TYPES, entityText, formatFullDate, formatTime } from './auditFormat'
import { ActionLabel, Amount, People } from './AuditParts'

const SUBHEADING_CLASS = 'text-base font-semibold text-on-surface'

function ChangesTable({ cambios }) {
  return (
    <div className="flex flex-col gap-2">
      <h4 className={SUBHEADING_CLASS}>Qué cambió</h4>
      <div className="overflow-x-auto rounded-lg border border-outline-variant/30 bg-surface-container-lowest">
        <table className="w-full text-left text-base">
          <thead>
            <tr className="border-b border-outline-variant/30 text-sm font-semibold text-on-surface-variant">
              <th scope="col" className="px-3 py-2">Dato</th>
              <th scope="col" className="px-3 py-2">Antes</th>
              <th scope="col" className="px-3 py-2">Después</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-outline-variant/20">
            {cambios.map((cambio, index) => (
              <tr key={`${cambio.campo}-${index}`}>
                <td className="px-3 py-2 text-on-surface-variant">{cambio.campo}</td>
                <td className="px-3 py-2 text-on-surface-variant">{cambio.antes || '—'}</td>
                <td className="px-3 py-2 font-medium text-on-surface">{cambio.despues || '—'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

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
        <ul className="divide-y divide-outline-variant/20 rounded-lg border border-outline-variant/30 bg-surface-container-lowest">
          {state.eventos.map((evento) => (
            <li key={evento.evento_id} className="grid grid-cols-[3.5rem_minmax(0,1fr)_auto] items-start gap-x-3 gap-y-1 px-3 py-2.5">
              <span className="text-base text-on-surface-variant tabular-nums">{formatTime(evento.fecha)}</span>
              <span className="flex flex-col gap-1 min-w-0">
                <ActionLabel evento={evento} compact />
                <span className="text-base text-on-surface break-words">{evento.descripcion}</span>
                {evento.motivo && <span className="text-base text-on-surface-variant">Motivo: {evento.motivo}</span>}
              </span>
              <Amount monto={evento.monto} />
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

export default function AuditEventDetail({ evento }) {
  const { detalle } = evento
  const hasPeople = evento.usuario || evento.autorizante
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
    </div>
  )
}
