import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import useOrdenTabla from '../../hooks/useOrdenTabla'
import usePagination from '../../hooks/usePagination'
import { formatCount } from '../cuota/cuotaPeriod'
import { formatAmount, formatDni } from '../personas/format'
import DataTable from '../shared/DataTable'
import InactiveTag from '../shared/InactiveTag'
import SortableHeader from '../shared/SortableHeader'
import StatusBadge from '../shared/StatusBadge'
import TableMessageRow from '../shared/TableMessageRow'
import TablePagination from '../shared/TablePagination'
import TableSearchInput from '../shared/TableSearchInput'
import { ROW_LINK_CLASS } from '../shared/rowLink'
import { matchesSearch } from '../shared/search'
import { STATE_BADGES, profilePath, validityText } from './becadosReport'

const HEADER_CLASS = 'px-4 py-3 normal-case tracking-normal font-semibold'
const CELL_CLASS = 'px-4 py-3 align-top'

const SORT_VALUES = {
  name: (fila) => `${fila.apellido}, ${fila.nombre}`,
  category: (fila) => (fila.tipo === 'Jugador' ? fila.categoria_deportiva : ''),
  discount: (fila) => Number(fila.porcentaje ?? fila.monto ?? 0),
  start: (fila) => fila.periodo_desde,
}

const discountText = (fila) => fila.descuento ?? formatAmount(fila.monto)

function PersonCell({ fila }) {
  return (
    <td className={CELL_CLASS}>
      <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
        <Link
          to={profilePath(fila)}
          className={`font-semibold text-on-surface ${ROW_LINK_CLASS}`}
          title={`Ver el estado financiero de ${fila.apellido}, ${fila.nombre}`}
        >
          {fila.apellido}, {fila.nombre}
        </Link>
        {!fila.socio_activo && <InactiveTag>De baja</InactiveTag>}
      </span>
      <span className="block text-sm text-on-surface-variant">
        {fila.tipo} · DNI {formatDni(fila.dni)}
      </span>
    </td>
  )
}

export default function BecadosTable({ filas, onClearFilters, canClear }) {
  const [search, setSearch] = useState('')

  const matching = useMemo(() => {
    const text = search.trim()
    if (!text) return filas
    return filas.filter((row) => matchesSearch(text, [row.apellido, row.nombre, row.dni, row.motivo]))
  }, [filas, search])

  const { ordenadas: sorted, orden: sort, ordenarPor: sortBy } = useOrdenTabla(matching, SORT_VALUES)
  const { visibleRows, withPageReset, paginationProps } = usePagination(sorted)
  const sortAndReset = withPageReset(sortBy)
  const isSearching = search.trim() !== ''

  const emptyText = filas.length === 0
    ? 'No hay becas para los filtros elegidos.'
    : 'Ninguna beca coincide con la búsqueda.'

  return (
    <div className="min-w-0">
      <div className="px-4 sm:px-5 py-4 border-b border-outline-variant/20 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <TableSearchInput
          value={search}
          onChange={withPageReset(setSearch)}
          placeholder="Nombre, DNI o motivo"
          label="Buscar becados"
        />
        <p className="text-base text-on-surface-variant tabular-nums" aria-live="polite">
          {isSearching ? `${formatCount(matching.length)} de ${formatCount(filas.length)} becas` : `${formatCount(filas.length)} ${filas.length === 1 ? 'beca' : 'becas'}`}
        </p>
      </div>

      <DataTable
        headerCase="title"
        headers={(
          <>
            <SortableHeader className={HEADER_CLASS} etiqueta="Socio / Jugador" columna="name" orden={sort} onOrdenar={sortAndReset} />
            <SortableHeader className={`${HEADER_CLASS} max-md:hidden`} etiqueta="Categoría" columna="category" orden={sort} onOrdenar={sortAndReset} />
            <SortableHeader className={`${HEADER_CLASS} text-right`} etiqueta="Descuento" columna="discount" orden={sort} onOrdenar={sortAndReset} />
            <SortableHeader className={`${HEADER_CLASS} max-sm:hidden`} etiqueta="Vigencia" columna="start" orden={sort} onOrdenar={sortAndReset} />
            <th className={`${HEADER_CLASS} max-lg:hidden`} scope="col">Motivo</th>
            <th className={HEADER_CLASS} scope="col">Estado</th>
          </>
        )}
      >
        <TableMessageRow
          colSpan={6}
          isEmpty={visibleRows.length === 0}
          emptyText={emptyText}
          onClearFilters={filas.length === 0 ? (canClear ? onClearFilters : undefined) : () => withPageReset(setSearch)('')}
        />

        {visibleRows.map((fila) => (
          <tr key={fila.beca_id} className="hover:bg-surface-container-low/70 transition-colors">
            <PersonCell fila={fila} />
            <td className={`${CELL_CLASS} text-on-surface-variant max-md:hidden`}>{fila.tipo === 'Jugador' ? fila.categoria_deportiva : '—'}</td>
            <td className={`${CELL_CLASS} text-right whitespace-nowrap font-semibold text-on-surface`}>
              {discountText(fila)}
              <span className="sm:hidden block font-normal text-sm text-on-surface-variant">{validityText(fila)}</span>
            </td>
            <td className={`${CELL_CLASS} whitespace-nowrap text-on-surface-variant max-sm:hidden`}>{validityText(fila)}</td>
            <td className={`${CELL_CLASS} max-lg:hidden`}>
              <span className="block text-on-surface">{fila.motivo}</span>
              {fila.autorizado_por && <span className="block text-sm text-on-surface-variant">Autorizó: {fila.autorizado_por}</span>}
            </td>
            <td className={CELL_CLASS}>
              <StatusBadge badge={STATE_BADGES[fila.estado] ?? { label: fila.estado, tono: 'neutro' }} size="md" />
            </td>
          </tr>
        ))}
      </DataTable>

      {sorted.length > 0 && <TablePagination id="becados-rows-per-page" {...paginationProps} />}
    </div>
  )
}
