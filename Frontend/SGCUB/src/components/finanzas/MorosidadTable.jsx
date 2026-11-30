import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import DataTable from '../shared/DataTable'
import SortableHeader from '../shared/SortableHeader'
import TableMessageRow from '../shared/TableMessageRow'
import TablePagination from '../shared/TablePagination'
import TableSearchInput from '../shared/TableSearchInput'
import useOrdenTabla from '../../hooks/useOrdenTabla'
import usePagination from '../../hooks/usePagination'
import { matchesSearch } from '../shared/search'
import { formatAmount, formatDni } from '../personas/format'
import { profilePath } from './delinquencyFilters'
import SelectionBar from '../shared/SelectionBar'
import InactiveTag from '../shared/InactiveTag'
import { PrimaryButton } from '../personas/tabs/parts'

const HEADER_CLASS = 'px-4 py-3 normal-case tracking-normal font-semibold'
const CHECKBOX_CLASS = 'w-4 h-4 accent-primary cursor-pointer'

const SORT_VALUES = {
  name: (fila) => `${fila.apellido}, ${fila.nombre}`,
  category: (fila) => (fila.tipo === 'Jugador' ? fila.categoria_deportiva : ''),
  cuotas: (fila) => fila.cuotas_vencidas,
  debt: (fila) => Number(fila.monto_adeudado),
}

const TYPE_BADGES = {
  Jugador: 'bg-primary/10 text-primary border-primary/20',
  Socio: 'bg-surface-container-high text-on-surface-variant border-outline-variant/40',
}

const sumDebt = (rows) => rows.reduce((total, row) => total + Number(row.monto_adeudado ?? 0), 0)

function SelectAllCheckbox({ rows, selectedIds, onChange }) {
  const selectedCount = rows.filter((row) => selectedIds.has(row.socio_id)).length
  const allSelected = rows.length > 0 && selectedCount === rows.length
  return (
    <input
      type="checkbox"
      className={CHECKBOX_CLASS}
      checked={allSelected}
      ref={(element) => {
        if (element) element.indeterminate = selectedCount > 0 && !allSelected
      }}
      disabled={rows.length === 0}
      onChange={() => onChange(!allSelected, rows)}
      aria-label={allSelected ? 'Quitar la selección de todos los socios' : 'Seleccionar todos los socios'}
    />
  )
}

function MorosidadTable({
  filas = [],
  selectedIds = new Set(),
  onToggleRow,
  onToggleAll,
  onNotify,
  onClearSelection,
}) {
  const navigate = useNavigate()
  const [search, setSearch] = useState('')

  const matching = useMemo(() => {
    const text = search.trim()
    if (!text) return filas
    return filas.filter((row) => matchesSearch(text, [row.apellido, row.nombre, row.dni, row.numero_socio]))
  }, [filas, search])

  const { ordenadas: sorted, orden: sort, ordenarPor: sortBy } = useOrdenTabla(matching, SORT_VALUES)
  const { visibleRows, withPageReset, paginationProps } = usePagination(sorted)
  const sortAndReset = withPageReset(sortBy)

  const selectedRows = useMemo(() => filas.filter((fila) => selectedIds.has(fila.socio_id)), [filas, selectedIds])

  return (
    <div className="min-w-0">
      <div className="px-4 sm:px-5 py-4 border-b border-outline-variant/20 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <TableSearchInput
          value={search}
          onChange={withPageReset(setSearch)}
          placeholder="Nombre, DNI o N° de socio"
          label="Buscar morosos"
        />
        {selectedRows.length === 0 && (
          <p className="text-base text-on-surface-variant">Marcá socios en la lista para notificarlos por email.</p>
        )}
      </div>

      {selectedRows.length > 0 && (
        <SelectionBar
          count={selectedRows.length}
          singular="socio seleccionado"
          plural="socios seleccionados"
          detail={<>Deuda total <strong className="font-semibold text-on-surface tabular-nums">{formatAmount(sumDebt(selectedRows))}</strong></>}
          onClear={onClearSelection}
        >
          <PrimaryButton icon="notifications" onClick={onNotify}>Notificar por email</PrimaryButton>
        </SelectionBar>
      )}

      <DataTable
        tableClassName="min-w-[720px]"
        headers={(
          <>
            <th className="py-3 pl-4 sm:pl-5 pr-2 w-10" scope="col">
              <SelectAllCheckbox rows={matching} selectedIds={selectedIds} onChange={onToggleAll} />
            </th>
            <SortableHeader className={HEADER_CLASS} etiqueta="Socio / Jugador" columna="name" orden={sort} onOrdenar={sortAndReset} />
            <SortableHeader className={HEADER_CLASS} etiqueta="Categoría" columna="category" orden={sort} onOrdenar={sortAndReset} />
            <SortableHeader className={HEADER_CLASS} etiqueta="Cuotas adeudadas" columna="cuotas" orden={sort} onOrdenar={sortAndReset} />
            <SortableHeader className={`${HEADER_CLASS} text-right`} etiqueta="Monto deuda" columna="debt" orden={sort} onOrdenar={sortAndReset} />
          </>
        )}
      >
        <TableMessageRow
          colSpan={5}
          isLoading={false}
          isEmpty={visibleRows.length === 0}
          emptyText={matching.length === 0 ? 'Ningún socio moroso coincide con la búsqueda.' : 'No hay socios con deuda vencida.'}
        />

        {visibleRows.map((fila) => {
          const selected = selectedIds.has(fila.socio_id)
          return (
            <tr
              key={fila.socio_id}
              onClick={() => navigate(profilePath(fila))}
              onKeyDown={(event) => {
                if (event.key === 'Enter' || event.key === ' ') {
                  event.preventDefault()
                  navigate(profilePath(fila))
                }
              }}
              tabIndex={0}
              role="button"
              title={`Ver estado financiero de ${fila.apellido}, ${fila.nombre}`}
              className={`cursor-pointer transition-colors focus:outline-none focus-visible:bg-surface-container-low ${
                selected ? 'bg-primary/5' : 'hover:bg-surface-container-low/70'
              }`}
            >
              <td
                className="py-3 pl-4 sm:pl-5 pr-2 w-10"
                onClick={(event) => event.stopPropagation()}
              >
                <input
                  type="checkbox"
                  className={CHECKBOX_CLASS}
                  checked={selected}
                  onChange={() => onToggleRow?.(fila.socio_id)}
                  aria-label={`Seleccionar a ${fila.apellido}, ${fila.nombre}`}
                />
              </td>
              <td className="px-4 py-3">
                <span className="flex items-center gap-2">
                  <span className="font-semibold text-on-surface">{fila.apellido}, {fila.nombre}</span>
                  {fila.socio_activo === false && <InactiveTag>De baja</InactiveTag>}
                  <span className={`inline-flex px-2 py-0.5 rounded-full text-xs font-semibold border ${TYPE_BADGES[fila.tipo] ?? TYPE_BADGES.Socio}`}>
                    {fila.tipo}
                  </span>
                </span>
                <span className="block text-sm text-on-surface-variant">DNI {formatDni(fila.dni)}</span>
              </td>
              <td className="px-4 py-3 text-on-surface-variant">{fila.tipo === 'Jugador' ? fila.categoria_deportiva : '—'}</td>
              <td className="px-4 py-3 text-on-surface">{fila.cuotas_vencidas}</td>
              <td className="px-4 py-3 text-right whitespace-nowrap font-semibold text-error">{formatAmount(fila.monto_adeudado)}</td>
            </tr>
          )
        })}
      </DataTable>

      <TablePagination id="morosidad-rows-per-page" {...paginationProps} />
    </div>
  )
}

export default MorosidadTable
