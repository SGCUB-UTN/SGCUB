import { DetailList } from '../shared/ExpandableRow'
import { formatPeriod } from '../shared/periodFormat'
import { LEAVE_TYPES, entityText, formatFullDate } from './auditFormat'
import { Amount, ChangesTable, People } from './AuditParts'
import { ConsequencesLoader } from './AuditTimeline'
import ViewHistoryButton from './ViewHistoryButton'
import ViewReceiptButton from './ViewReceiptButton'

export default function AuditEventDetail({ evento }) {
  const { detalle, entidad } = evento
  const hasHistory = Boolean(entidad && (entidad.id || entidad.etiqueta))
  return (
    <div className="flex flex-col gap-5">
      <DetailList
        items={[
          { label: 'Fecha y hora', value: formatFullDate(evento.fecha) },
          { label: 'Transacción', value: entityText(evento.entidad) },
          { label: 'Quién', value: <People evento={evento} /> },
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
      {evento.consecuencias_count > 0 && <ConsequencesLoader eventoId={evento.evento_id} count={evento.consecuencias_count} title="Qué hizo el sistema como consecuencia" />}
      {(hasHistory || evento.comprobante_id) && (
        <div className="flex flex-wrap items-center gap-3">
          {hasHistory && <ViewHistoryButton entidad={entidad} label={`Ver historial de ${entityText(entidad)}`} />}
          <ViewReceiptButton comprobanteId={evento.comprobante_id} />
        </div>
      )}
    </div>
  )
}
