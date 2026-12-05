import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import DocumentationStatus from '../documental/DocumentationStatus'
import { DOCUMENTATION_LABELS } from '../documental/documentationStates'
import AccountStatus from '../finanzas/AccountStatus'
import { accountDebt } from '../finanzas/accountDebt'
import ActiveStatusBadge from '../shared/ActiveStatusBadge'
import ClearFiltersButton from '../shared/ClearFiltersButton'
import DataTable from '../shared/DataTable'
import ExportMenu from '../shared/ExportMenu'
import FilterSelect from '../shared/FilterSelect'
import LigaDocumentosMenu from '../ligas/LigaDocumentosMenu'
import MultiFilter from '../reportes/MultiFilter'
import TableMessageRow from '../shared/TableMessageRow'
import useCategoriaDownloads from '../../hooks/useCategoriaDownloads'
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
import { formatDni, isActiveStatus } from '../personas/format'

const NO_LEAGUE = 'sin_liga'
const COLUMN_COUNT = 7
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

const fullName = (jugador) => `${jugador.socio?.nombre ?? ''} ${jugador.socio?.apellido ?? ''}`.trim()
const leagueAbbreviations = (jugador) => (jugador.ligas ?? []).map((liga) => liga.abreviatura).join(', ')

const EXPORT_COLUMNS = [
  { header: 'N° socio', value: (jugador) => jugador.socio?.numero_socio },
  { header: 'Nombre y apellido', value: fullName },
  { header: 'DNI', value: (jugador) => formatDni(jugador.socio?.dni) },
  { header: 'Ligas', value: leagueAbbreviations },
  { header: 'Documentación', value: (jugador) => DOCUMENTATION_LABELS[jugador.documentacion?.estado] },
  { header: 'Deuda', value: (jugador) => formatExportAmount(accountDebt(jugador.socio?.cuenta)) },
  { header: 'Cuotas vencidas', value: (jugador) => jugador.socio?.cuenta?.cuotas_vencidas ?? 0 },
  { header: 'Estado', value: stateLabel },
]

const leagueOptions = (jugadores) => {
  const leagues = new Map()
  jugadores.forEach((jugador) => (jugador.ligas ?? []).forEach((liga) => leagues.set(String(liga.liga_id), liga)))
  return [...leagues.values()].sort((a, b) => a.nombre.localeCompare(b.nombre, 'es'))
}

const matchesLeague = (jugador, value) => {
  if (value === ALL) return true
  const ligas = jugador.ligas ?? []
  if (value === NO_LEAGUE) return ligas.length === 0
  return ligas.some((liga) => String(liga.liga_id) === value)
}

const leagueLabel = (value, leagues) => {
  if (value === ALL) return null
  if (value === NO_LEAGUE) return 'Liga: Sin liga'
  const league = leagues.find((liga) => String(liga.liga_id) === value)
  return league ? `Liga: ${league.nombre}` : null
}

function LeaguesText({ ligas = [] }) {
  if (ligas.length === 0) return <span className="text-on-surface-variant">—</span>
  return <span title={ligas.map((liga) => liga.nombre).join(', ')}>{ligas.map((liga) => liga.abreviatura).join(', ')}</span>
}

function CategoriaJugadoresTable({ jugadores, categoria }) {
  const navigate = useNavigate()
  const [statuses, setStatuses] = useState(DEFAULT_STATUSES)
  const [league, setLeague] = useState(ALL)
  const [documentation, setDocumentation] = useState(ALL)
  const [account, setAccount] = useState(ALL)

  const leagues = useMemo(() => leagueOptions(jugadores), [jugadores])
  const hasPlayersWithoutLeague = jugadores.some((jugador) => !jugador.ligas?.length)
  const filtered = useMemo(() => jugadores.filter((jugador) => (
    matchesStatus(jugador, statuses)
    && matchesLeague(jugador, league)
    && matchesDocumentationFilter(jugador.documentacion, documentation)
    && matchesAccountFilter(jugador.socio?.cuenta, account)
  )), [jugadores, statuses, league, documentation, account])

  const hasFilters = !sameStatuses(statuses, DEFAULT_STATUSES) || league !== ALL || documentation !== ALL || account !== ALL
  const clearFilters = () => {
    setStatuses(DEFAULT_STATUSES)
    setLeague(ALL)
    setDocumentation(ALL)
    setAccount(ALL)
  }

  const {
    isDownloadingPlanillas,
    isDownloadingDocumentacion,
    downloadPlanillas,
    downloadDocumentacion,
  } = useCategoriaDownloads()
  const target = { categoria, jugadorIds: hasFilters ? filtered.map((jugador) => jugador.jugador_id) : null }
  const scopeText = hasFilters ? 'Jugadores filtrados' : 'Toda la categoría'
  const noPlayers = filtered.length === 0
  const hasPlanillaEligible = filtered.some((jugador) => jugador.tipo_baja !== 'completa')
  const hasDocumentation = filtered.some((jugador) => jugador.tiene_documentacion)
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
          <FilterSelect
            className={FILTER_CLASS}
            width="sm:w-40"
            value={league}
            onChange={(event) => setLeague(event.target.value)}
            aria-label="Filtrar por liga"
          >
            <option value={ALL}>Todas las ligas</option>
            {leagues.map((liga) => <option key={liga.liga_id} value={String(liga.liga_id)}>{liga.abreviatura || liga.nombre}</option>)}
            {hasPlayersWithoutLeague && <option value={NO_LEAGUE}>Sin liga</option>}
          </FilterSelect>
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
            title={`Jugadores de ${categoria.nombre}`}
            filename={`jugadores-${String(categoria.nombre ?? '').trim().toLowerCase().replace(/\s+/g, '-')}`}
            columns={EXPORT_COLUMNS}
            items={filtered}
            filters={[
              !sameStatuses(statuses, DEFAULT_STATUSES) && statusDescription(statuses),
              leagueLabel(league, leagues),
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
            <th className="hidden md:table-cell py-3 px-4 pl-6 w-28 whitespace-nowrap" scope="col">N° Socio</th>
            <th className="py-3 px-3 pl-4 md:px-4" scope="col">Nombre y Apellido</th>
            <th className="hidden md:table-cell py-3 px-4" scope="col">DNI</th>
            <th className="hidden md:table-cell py-3 px-4" scope="col">Ligas</th>
            <th className="py-3 px-3 md:px-4 whitespace-nowrap" scope="col">Documentación</th>
            <th className="py-3 px-3 pr-4 md:px-4 whitespace-nowrap text-right" scope="col">Financiero</th>
            <th className="hidden md:table-cell py-3 px-4" scope="col">Estado</th>
          </>
        )}
      >
        <TableMessageRow
          colSpan={COLUMN_COUNT}
          isEmpty={filtered.length === 0}
          emptyText="Ningún jugador de la categoría coincide con los filtros."
          onClearFilters={clearFilters}
        />

        {filtered.map((jugador) => (
          <tr
            key={jugador.jugador_id}
            onClick={() => navigate(`/padron/jugadores/${jugador.jugador_id}`)}
            className="hover:bg-surface-container-low/80 transition-colors cursor-pointer"
          >
            <td className="hidden md:table-cell py-3 px-4 pl-6 font-bold text-primary text-base">
              {jugador.socio?.numero_socio ? `#${jugador.socio.numero_socio}` : '—'}
            </td>
            <td className="py-3 px-3 pl-4 md:px-4 font-medium text-base">{fullName(jugador)}</td>
            <td className="hidden md:table-cell py-3 px-4 text-on-surface-variant">{formatDni(jugador.socio?.dni)}</td>
            <td className="hidden md:table-cell py-3 px-4 text-base text-on-surface"><LeaguesText ligas={jugador.ligas} /></td>
            <td className="py-3 px-3 md:px-4"><DocumentationStatus documentacion={jugador.documentacion} /></td>
            <td className="py-3 px-3 pr-4 md:px-4 text-right whitespace-nowrap"><AccountStatus cuenta={jugador.socio?.cuenta} /></td>
            <td className="hidden md:table-cell py-3 px-4">
              <ActiveStatusBadge
                isActive={isActiveStatus(jugador.estado?.nombre)}
                label={stateLabel(jugador)}
              />
            </td>
          </tr>
        ))}
      </DataTable>
    </div>
  )
}

export default CategoriaJugadoresTable
