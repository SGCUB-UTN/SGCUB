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
import FilterSelect from '../shared/FilterSelect'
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
const stateLabel = (jugador) => (isActiveStatus(jugador.estado?.nombre) ? jugador.estado?.nombre : 'Baja parcial')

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

const DOWNLOAD_BUTTON_CLASS = 'inline-flex items-center justify-center gap-1.5 h-10 px-3 w-full sm:w-auto shrink-0 bg-surface-container-low hover:bg-surface-container-high border border-outline-variant/40 rounded text-base font-medium transition-colors cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/60'

function DownloadButton({ icon, label, title, busy, disabled, onClick, className = '' }) {
  return (
    <span className="inline-flex w-full sm:w-auto" title={title}>
      <button type="button" onClick={onClick} disabled={disabled || busy} className={`${DOWNLOAD_BUTTON_CLASS} ${className}`}>
        <span className={`material-symbols-outlined text-[20px] ${busy ? 'animate-spin' : ''}`} aria-hidden="true">
          {busy ? 'progress_activity' : icon}
        </span>
        <span>{busy ? 'Descargando...' : label}</span>
      </button>
    </span>
  )
}

function LigaJugadoresTable({ jugadores, liga, onRemove }) {
  const navigate = useNavigate()
  const [category, setCategory] = useState(ALL_CATEGORIES)
  const [documentation, setDocumentation] = useState(ALL)
  const [account, setAccount] = useState(ALL)

  const categories = useMemo(() => categoryOptions(jugadores), [jugadores])
  const hasUncategorized = useMemo(() => jugadores.some((jugador) => !jugador.categoria?.categoria_id), [jugadores])
  const filtered = useMemo(() => jugadores.filter((jugador) => (
    jugadorCategoryMatches(jugador, category)
    && matchesDocumentationFilter(jugador.documentacion, documentation)
    && matchesAccountFilter(jugador.socio?.cuenta, account)
  )), [jugadores, category, documentation, account])
  const { ordenadas: sorted, orden: sort, ordenarPor: sortBy } = useOrdenTabla(filtered, SORT_VALUES, INITIAL_SORT)

  const hasFilters = category !== ALL_CATEGORIES || documentation !== ALL || account !== ALL
  const clearFilters = () => {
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
  const scopeText = hasFilters ? 'los jugadores filtrados' : 'toda la liga'
  const noPlayers = sorted.length === 0
  const zipDisabled = noPlayers || (!hasFilters && !liga.tiene_documentacion)

  return (
    <div className="min-w-0 bg-surface-container-lowest border border-outline-variant/30 rounded-lg shadow-sm">
      <div className="p-4 border-b border-outline-variant/20 flex flex-col xl:flex-row items-stretch xl:items-center justify-between gap-3">
        <div className="flex flex-1 min-w-0 flex-col sm:flex-row sm:flex-wrap items-stretch sm:items-center gap-2">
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
          <DownloadButton
            icon="description"
            label="Planillas"
            className="text-primary"
            title={noPlayers ? 'No hay jugadores para descargar' : `Descargar planillas de ${scopeText} (jugadores con apto vigente)`}
            busy={isDownloadingPlanillas(target)}
            disabled={noPlayers}
            onClick={() => downloadPlanillas(target)}
          />
          <DownloadButton
            icon="folder_zip"
            label="Documentación"
            className="text-on-surface-variant"
            title={zipDisabled ? 'No hay documentos ni fotos cargadas para descargar' : `Descargar documentación de ${scopeText} en ZIP`}
            busy={isDownloadingDocumentacion(target)}
            disabled={zipDisabled}
            onClick={() => downloadDocumentacion(target)}
          />
          <ExportMenu
            title={`Jugadores de ${liga.nombre}`}
            filename={`jugadores-${fileSlug(liga.nombre)}`}
            columns={EXPORT_COLUMNS}
            items={sorted}
            filters={[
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
            <SortableHeader className="py-3 px-4 pl-6 w-28 whitespace-nowrap" etiqueta="N° Socio" columna="number" orden={sort} onOrdenar={sortBy} />
            <SortableHeader className="py-3 px-4" etiqueta="Apellido y nombre" columna="name" orden={sort} onOrdenar={sortBy} />
            <th className="py-3 px-4" scope="col">DNI</th>
            <SortableHeader className="py-3 px-4" etiqueta="Categoría" columna="category" orden={sort} onOrdenar={sortBy} />
            <SortableHeader className="py-3 px-4 whitespace-nowrap" etiqueta="Documentación" columna="documentation" orden={sort} onOrdenar={sortBy} />
            <SortableHeader className="py-3 px-4 whitespace-nowrap text-right" etiqueta="Financiero" columna="account" orden={sort} onOrdenar={sortBy} />
            <SortableHeader className="py-3 px-4" etiqueta="Estado" columna="state" orden={sort} onOrdenar={sortBy} />
            <th className="py-3 px-4 pr-6 text-right" scope="col">Acciones</th>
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
              <td className="py-3 px-4 pl-6 font-bold text-primary text-base">
                {jugador.socio?.numero_socio ? `#${jugador.socio.numero_socio}` : '—'}
              </td>
              <td className="py-3 px-4 font-medium text-base">{fullName(jugador)}</td>
              <td className="py-3 px-4 text-on-surface-variant">{formatDni(jugador.socio?.dni)}</td>
              <td className="py-3 px-4 text-on-surface-variant">{categoryNames(jugador) || '—'}</td>
              <td className="py-3 px-4"><DocumentationStatus documentacion={jugador.documentacion} /></td>
              <td className="py-3 px-4 text-right whitespace-nowrap"><AccountStatus cuenta={jugador.socio?.cuenta} /></td>
              <td className="py-3 px-4">
                <ActiveStatusBadge isActive={active} label={stateLabel(jugador)} />
              </td>
              <td className="py-3 px-4 pr-6">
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
