import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import DocumentationStatus from '../documental/DocumentationStatus'
import { DOCUMENTATION_LABELS, documentationSeverity } from '../documental/documentationStates'
import AccountStatus from '../finanzas/AccountStatus'
import { accountDebt } from '../finanzas/accountDebt'
import ActiveStatusBadge from '../shared/ActiveStatusBadge'
import CategoryFilter from '../shared/CategoryFilter'
import { ALL_CATEGORIES, categoryFilterDescription, jugadorCategoryMatches } from '../shared/categoryFilters'
import ClearFiltersButton from '../shared/ClearFiltersButton'
import DataTable from '../shared/DataTable'
import ExportMenu from '../shared/ExportMenu'
import LigaDocumentosMenu from './LigaDocumentosMenu'
import FilterSelect from '../shared/FilterSelect'
import MultiFilter from '../reportes/MultiFilter'
import SortableHeader from '../shared/SortableHeader'
import TableMessageRow from '../shared/TableMessageRow'
import { formatExportAmount } from '../shared/listExport'
import {
  ACCOUNT_FILTERS,
  ALL,
  DOCUMENTATION_FILTERS,
  FILTER_CLASS,
  FILTER_WIDTH,
  filterLabel,
  matchesAccountFilter,
  matchesDocumentationFilter,
} from '../shared/listFilters'
import useLigaDownloads from '../../hooks/useLigaDownloads'
import useOrdenTabla from '../../hooks/useOrdenTabla'
import { formatDni, isActiveStatus } from '../personas/format'

const COLUMN_COUNT = 8

const fullName = (jugador) => `${jugador.socio?.apellido ?? ''}, ${jugador.socio?.nombre ?? ''}`
const categoryNames = (jugador) => [jugador.categoria?.nombre, jugador.categoria_secundaria?.nombre].filter(Boolean).join(', ')
const STATUS_ACTIVE = 'activo'
const STATUS_PARTIAL = 'baja_parcial'
const STATUS_FULL = 'baja'
const STATUS_OPTIONS = [
  { value: STATUS_ACTIVE, label: 'Activos' },
  { value: STATUS_FULL, label: 'De baja' },
  { value: STATUS_PARTIAL, label: 'Baja parcial' },
]
const DEFAULT_STATUSES = [STATUS_ACTIVE, STATUS_PARTIAL]

const playerStatus = (jugador) => {
  if (jugador.tipo_baja === 'completa') return STATUS_FULL
  if (jugador.tipo_baja === 'parcial') return STATUS_PARTIAL
  return STATUS_ACTIVE
}
const matchesStatus = (jugador, statuses) => statuses.length === 0 || statuses.includes(playerStatus(jugador))
const sameStatuses = (a, b) => a.length === b.length && a.every((value) => b.includes(value))
const statusDescription = (statuses) => (statuses.length === 0
  ? null
  : `Estado: ${STATUS_OPTIONS.filter((option) => statuses.includes(option.value)).map((option) => option.label).join(', ')}`)

const stateLabel = (jugador) => {
  const status = playerStatus(jugador)
  if (status === STATUS_FULL) return 'De baja'
  if (status === STATUS_PARTIAL) return 'Baja parcial'
  return jugador.estado?.nombre ?? 'Activo'
}

const SORT_VALUES = {
  number: (jugador) => Number(jugador.socio?.numero_socio ?? 0),
  name: fullName,
  category: categoryNames,
  documentation: (jugador) => documentationSeverity(jugador.documentacion),
  account: (jugador) => accountDebt(jugador.socio?.cuenta),
  state: (jugador) => jugador.estado?.nombre ?? '',
}
const INITIAL_SORT = { columna: 'name', direccion: 'asc' }

const EXPORT_COLUMNS = [
  { header: 'N° socio', value: (jugador) => jugador.socio?.numero_socio },
  { header: 'Apellido y nombre', value: fullName },
  { header: 'DNI', value: (jugador) => formatDni(jugador.socio?.dni) },
  { header: 'Categoría', value: categoryNames },
  { header: 'Documentación', value: (jugador) => DOCUMENTATION_LABELS[jugador.documentacion?.estado] },
  { header: 'Deuda', value: (jugador) => formatExportAmount(accountDebt(jugador.socio?.cuenta)) },
  { header: 'Cuotas vencidas', value: (jugador) => jugador.socio?.cuenta?.cuotas_vencidas ?? 0 },
  { header: 'Estado', value: stateLabel },
]

const categoryOptions = (jugadores) => {
  const categories = new Map()
  jugadores.forEach(({ categoria }) => {
    if (categoria?.categoria_id) {
      categories.set(categoria.categoria_id, { value: String(categoria.categoria_id), name: categoria.nombre, gender: categoria.genero ?? '' })
    }
  })
  return [...categories.values()].sort((a, b) => a.name.localeCompare(b.name, 'es', { numeric: true }))
}

const fileSlug = (text) => String(text ?? '').trim().toLowerCase().replace(/\s+/g, '-')

function LigaJugadoresTable({ jugadores, liga, onRemove }) {
  const navigate = useNavigate()
  const [statuses, setStatuses] = useState(DEFAULT_STATUSES)
  const [category, setCategory] = useState(ALL_CATEGORIES)
  const [documentation, setDocumentation] = useState(ALL)
  const [account, setAccount] = useState(ALL)

  const categories = useMemo(() => categoryOptions(jugadores), [jugadores])
  const hasUncategorized = useMemo(() => jugadores.some((jugador) => !jugador.categoria?.categoria_id), [jugadores])
  const filtered = useMemo(() => jugadores.filter((jugador) => (
    matchesStatus(jugador, statuses)
    && jugadorCategoryMatches(jugador, category)
    && matchesDocumentationFilter(jugador.documentacion, documentation)
    && matchesAccountFilter(jugador.socio?.cuenta, account)
  )), [jugadores, statuses, category, documentation, account])
  const { ordenadas: sorted, orden: sort, ordenarPor: sortBy } = useOrdenTabla(filtered, SORT_VALUES, INITIAL_SORT)

  const hasFilters = !sameStatuses(statuses, DEFAULT_STATUSES)
    || category !== ALL_CATEGORIES
    || documentation !== ALL
    || account !== ALL
  const clearFilters = () => {
    setStatuses(DEFAULT_STATUSES)
    setCategory(ALL_CATEGORIES)
    setDocumentation(ALL)
    setAccount(ALL)
  }

  const {
    isDownloadingPlanillas,
    isDownloadingDocumentacion,
    downloadPlanillas,
    downloadDocumentacion,
  } = useLigaDownloads()
  const target = { liga, jugadorIds: hasFilters ? sorted.map((jugador) => jugador.jugador_id) : null }
  const scopeText = hasFilters ? 'Jugadores filtrados' : 'Toda la liga'
  const noPlayers = sorted.length === 0
  const hasPlanillaEligible = sorted.some((jugador) => jugador.tipo_baja !== 'completa')
  const hasDocumentation = sorted.some((jugador) => jugador.tiene_documentacion)
  const planillasDisabledReason = noPlayers
    ? 'No hay jugadores para descargar'
    : (!hasPlanillaEligible ? 'Los jugadores filtrados están de baja completa' : null)
  const zipDisabledReason = noPlayers
    ? 'No hay jugadores para descargar'
    : (!hasDocumentation ? 'No hay documentos ni fotos cargadas' : null)

  return (
    <div className="min-w-0 bg-surface-container-lowest border border-outline-variant/30 rounded-lg shadow-sm">
      <div className="p-4 border-b border-outline-variant/20 flex flex-col xl:flex-row items-stretch xl:items-center justify-between gap-3">
        <div className="flex flex-1 min-w-0 flex-col sm:flex-row sm:flex-wrap items-stretch sm:items-center gap-2">
          <div className="w-full sm:w-48">
            <MultiFilter label="Estado" options={STATUS_OPTIONS} value={statuses} onChange={setStatuses} width={240} />
          </div>
          <CategoryFilter
            width={FILTER_WIDTH}
            value={category}
            categories={categories}
            hasUncategorized={hasUncategorized}
            onChange={setCategory}
          />
          <FilterSelect
            className={FILTER_CLASS}
            width={FILTER_WIDTH}
            value={documentation}
            onChange={(event) => setDocumentation(event.target.value)}
            aria-label="Filtrar por documentación"
          >
            {DOCUMENTATION_FILTERS.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
          </FilterSelect>
          <FilterSelect
            className={FILTER_CLASS}
            width={FILTER_WIDTH}
            value={account}
            onChange={(event) => setAccount(event.target.value)}
            aria-label="Filtrar por estado de cuenta"
          >
            {ACCOUNT_FILTERS.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
          </FilterSelect>
          <ClearFiltersButton onClick={clearFilters} visible={hasFilters} />
        </div>
        <div className="flex flex-col sm:flex-row items-stretch sm:items-start gap-2">
          <LigaDocumentosMenu
            scopeText={scopeText}
            busy={isDownloadingPlanillas(target) || isDownloadingDocumentacion(target)}
            planillasDisabledReason={planillasDisabledReason}
            zipDisabledReason={zipDisabledReason}
            onPlanillas={() => downloadPlanillas(target)}
            onDocumentacion={() => downloadDocumentacion(target)}
          />
          <ExportMenu
            title={`Jugadores de ${liga.nombre}`}
            filename={`jugadores-${fileSlug(liga.nombre)}`}
            columns={EXPORT_COLUMNS}
            items={sorted}
            filters={[
              statusDescription(statuses),
              categoryFilterDescription(category, categories),
              filterLabel(DOCUMENTATION_FILTERS, documentation, 'Documentación'),
              filterLabel(ACCOUNT_FILTERS, account, 'Cuenta'),
            ]}
          />
        </div>
      </div>

      <DataTable
        headerCase="title"
        headers={(
          <>
            <SortableHeader className="hidden md:table-cell py-3 px-4 pl-6 w-28 whitespace-nowrap" etiqueta="N° Socio" columna="number" orden={sort} onOrdenar={sortBy} />
            <SortableHeader className="py-3 px-4 pl-6 md:pl-4" etiqueta="Apellido y nombre" columna="name" orden={sort} onOrdenar={sortBy} />
            <th className="hidden md:table-cell py-3 px-4" scope="col">DNI</th>
            <SortableHeader className="py-3 px-4 pr-6 md:pr-4" etiqueta="Categoría" columna="category" orden={sort} onOrdenar={sortBy} />
            <SortableHeader className="hidden md:table-cell py-3 px-4 whitespace-nowrap" etiqueta="Documentación" columna="documentation" orden={sort} onOrdenar={sortBy} />
            <SortableHeader className="hidden md:table-cell py-3 px-4 whitespace-nowrap text-right" etiqueta="Financiero" columna="account" orden={sort} onOrdenar={sortBy} />
            <SortableHeader className="hidden md:table-cell py-3 px-4" etiqueta="Estado" columna="state" orden={sort} onOrdenar={sortBy} />
            <th className="hidden md:table-cell py-3 px-4 pr-6 text-right" scope="col">Acciones</th>
          </>
        )}
      >
        <TableMessageRow
          colSpan={COLUMN_COUNT}
          isEmpty={sorted.length === 0}
          emptyText="Ningún jugador de la liga coincide con los filtros."
          onClearFilters={clearFilters}
        />

        {sorted.map((jugador) => {
          const active = isActiveStatus(jugador.estado?.nombre)
          return (
            <tr
              key={jugador.jugador_id}
              onClick={() => navigate(`/padron/jugadores/${jugador.jugador_id}`)}
              className="hover:bg-surface-container-low/80 transition-colors cursor-pointer"
            >
              <td className="hidden md:table-cell py-3 px-4 pl-6 font-bold text-primary text-base">
                {jugador.socio?.numero_socio ? `#${jugador.socio.numero_socio}` : '—'}
              </td>
              <td className="py-3 px-4 pl-6 md:pl-4 font-medium text-base">{fullName(jugador)}</td>
              <td className="hidden md:table-cell py-3 px-4 text-on-surface-variant">{formatDni(jugador.socio?.dni)}</td>
              <td className="py-3 px-4 pr-6 md:pr-4 text-on-surface-variant">{categoryNames(jugador) || '—'}</td>
              <td className="hidden md:table-cell py-3 px-4"><DocumentationStatus documentacion={jugador.documentacion} /></td>
              <td className="hidden md:table-cell py-3 px-4 text-right whitespace-nowrap"><AccountStatus cuenta={jugador.socio?.cuenta} /></td>
              <td className="hidden md:table-cell py-3 px-4">
                <ActiveStatusBadge isActive={active} label={stateLabel(jugador)} />
              </td>
              <td className="hidden md:table-cell py-3 px-4 pr-6">
                <div className="flex items-center justify-end">
                  <button
                    type="button"
                    className="inline-flex items-center justify-center p-2 rounded-lg text-on-surface-variant hover:text-error hover:bg-error-container/60 transition-colors cursor-pointer"
                    onClick={(event) => {
                      event.stopPropagation()
                      onRemove(jugador)
                    }}
                    title="Quitar de la liga"
                    aria-label={`Quitar a ${jugador.socio?.nombre ?? ''} ${jugador.socio?.apellido ?? ''} de la liga`}
                  >
                    <span className="material-symbols-outlined text-[20px]" aria-hidden="true">person_remove</span>
                  </button>
                </div>
              </td>
            </tr>
          )
        })}
      </DataTable>
    </div>
  )
}

export default LigaJugadoresTable
