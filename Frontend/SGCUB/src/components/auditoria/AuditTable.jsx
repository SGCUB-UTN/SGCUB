import { Fragment, useState } from 'react'
import DataTable from '../shared/DataTable'
import ExpandableRow from '../shared/ExpandableRow'
import TableMessageRow from '../shared/TableMessageRow'
import AuditEventDetail from './AuditEventDetail'
import { consequencesText, dayLabel, formatTime, groupByDay } from './auditFormat'
import { ActionLabel, Amount, People, SocioLink } from './AuditParts'

const HEADER_CLASS = 'px-4 py-3 font-semibold'
const CELL_CLASS = 'px-4 py-3 align-top'
const COLUMNS = 7

function DayHeader({ dayKey }) {
  const { title, date } = dayLabel(dayKey)
  return (
    <tr className="bg-surface-container-low">
      <th colSpan={COLUMNS} scope="colgroup" className="px-4 py-2 text-left text-base font-semibold text-on-surface">
        {title} <span className="font-normal text-on-surface-variant tabular-nums">{date}</span>
      </th>
    </tr>
  )
}

function DetailCell({ evento }) {
  return (
    <td className={`${CELL_CLASS} min-w-[16rem]`}>
      <span className="flex flex-col gap-1">
        <span className="sm:hidden mb-1"><ActionLabel evento={evento} /></span>
        <span className="text-on-surface break-words">{evento.descripcion}</span>
        {evento.motivo && <span className="text-on-surface-variant break-words">Motivo: {evento.motivo}</span>}
        <span className="lg:hidden flex flex-col gap-1 mt-1 text-on-surface-variant">
          {evento.socio && <span>Socio: <span className="text-on-surface">{evento.socio.nombre}</span></span>}
          <People evento={evento} />
          {evento.monto !== null && <span>Monto: <Amount monto={evento.monto} /></span>}
        </span>
        {evento.consecuencias_count > 0 && (
          <span className="inline-flex items-center gap-1.5 mt-1 text-on-surface-variant">
            <span className="material-symbols-outlined" style={{ fontSize: 18 }} aria-hidden="true">account_tree</span>
            {consequencesText(evento.consecuencias_count)}
          </span>
        )}
      </span>
    </td>
  )
}

export default function AuditTable({ eventos, isEmpty, canClear, onClearFilters }) {
  const [expanded, setExpanded] = useState(() => new Set())

  const toggle = (eventoId) => setExpanded((current) => {
    const next = new Set(current)
    if (next.has(eventoId)) next.delete(eventoId)
    else next.add(eventoId)
    return next
  })

  return (
    <div className="min-w-0">
      <DataTable
        headerCase="title"
        headers={(
          <>
            <th className="w-10 py-3 pl-4 pr-0" scope="col"><span className="sr-only">Ver detalle</span></th>
            <th className={`${HEADER_CLASS} w-20`} scope="col">Hora</th>
            <th className={`${HEADER_CLASS} max-sm:hidden w-64`} scope="col">Acción</th>
            <th className={HEADER_CLASS} scope="col">Detalle</th>
            <th className={`${HEADER_CLASS} max-lg:hidden`} scope="col">Socio</th>
            <th className={`${HEADER_CLASS} max-lg:hidden`} scope="col">Quién</th>
            <th className={`${HEADER_CLASS} max-lg:hidden text-right`} scope="col">Monto</th>
          </>
        )}
      >
        <TableMessageRow
          colSpan={COLUMNS}
          isEmpty={isEmpty}
          emptyText={canClear ? 'No hay acciones registradas con estos filtros.' : 'Todavía no hay acciones registradas.'}
          onClearFilters={canClear ? onClearFilters : undefined}
        />
        {groupByDay(eventos).map((group) => (
          <Fragment key={group.key}>
            <DayHeader dayKey={group.key} />
            {group.eventos.map((evento) => (
              <ExpandableRow
                key={evento.evento_id}
                expanded={expanded.has(evento.evento_id)}
                onToggle={() => toggle(evento.evento_id)}
                label={`${evento.accion_nombre}: ${evento.descripcion}. ${expanded.has(evento.evento_id) ? 'Ocultar' : 'Ver'} detalle`}
                colSpan={COLUMNS}
                detail={<AuditEventDetail evento={evento} />}
              >
                <td className={`${CELL_CLASS} text-on-surface-variant tabular-nums`}>{formatTime(evento.fecha)}</td>
                <td className={`${CELL_CLASS} max-sm:hidden`}><ActionLabel evento={evento} /></td>
                <DetailCell evento={evento} />
                <td className={`${CELL_CLASS} max-lg:hidden`}><SocioLink socio={evento.socio} /></td>
                <td className={`${CELL_CLASS} max-lg:hidden`}><People evento={evento} /></td>
                <td className={`${CELL_CLASS} max-lg:hidden text-right`}><Amount monto={evento.monto} /></td>
              </ExpandableRow>
            ))}
          </Fragment>
        ))}
      </DataTable>
    </div>
  )
}
