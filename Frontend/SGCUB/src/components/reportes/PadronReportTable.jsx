import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import useOrdenTabla from '../../hooks/useOrdenTabla'
import usePagination from '../../hooks/usePagination'
import { formatAmount, formatDni } from '../personas/format'
import DataTable from '../shared/DataTable'
import InactiveTag from '../shared/InactiveTag'
import { PANEL_CLASS, PANEL_HEADING_CLASS } from '../shared/panel'
import { ROW_LINK_CLASS } from '../shared/rowLink'
import { matchesSearch } from '../shared/search'
import SectionHeading from '../shared/SectionHeading'
import SortableHeader from '../shared/SortableHeader'
import StatusBadge from '../shared/StatusBadge'
import TableMessageRow from '../shared/TableMessageRow'
import TablePagination from '../shared/TablePagination'
import TableSearchInput from '../shared/TableSearchInput'
import WhatsAppContactButton from '../shared/WhatsAppContactButton'
import { formatCount } from '../cuota/cuotaPeriod'
import { TEXT_BUTTON_CLASS } from '../shared/textButton'
import { peopleLabel } from './reportCharts'
import { EDUCATION_OPTIONS } from './reportFilters'

const CELL_CLASS = 'py-3 px-4 align-top'
const HEADER_CLASS = 'py-3 px-4 normal-case tracking-normal font-semibold'
const NOT_APPLICABLE = 'No aplica'
const NO_DATA = 'sin_datos'
const ROLE_LABELS = {
  socios: 'Socio',
  jugadores: 'Jugador',
  baja_parcial: 'Jugador de baja parcial',
  docentes: 'Docente',
  docentes_socios: 'Docente y socio',
}
const VACCINATION_BADGES = {
  al_dia: { label: 'Al día', tono: 'ok', icon: 'check_circle' },
  pendiente: { label: 'Vacunas pendientes', tono: 'alerta', icon: 'error' },
  sin_datos: { label: 'Sin datos', tono: 'neutro' },
}
const DOCUMENTATION_BADGES = {
  habilitado: { label: 'Habilitado', tono: 'ok', icon: 'check_circle' },
  inhabilitado: { label: 'Inhabilitado', tono: 'error', icon: 'block' },
}
const EDUCATION_LABELS = Object.fromEntries(EDUCATION_OPTIONS.map((option) => [option.value, option.label]))

const fullName = (row) => `${row.last_name}, ${row.first_name}`

const isIncomplete = (row) => (
  row.age === null || row.gender_id === null || row.locality_id === null || row.education === NO_DATA || row.vaccination === NO_DATA
)

const healthInsuranceOf = (row) => (row.coverage === null ? null : row.health_insurance ?? 'Sin obra social')

const leaguesOf = (row) => (row.leagues === null ? null : row.leagues.map((league) => league.name).join(', ') || 'Sin liga')

const muted = (text) => <span className="text-on-surface-variant">{text}</span>

const textOrMuted = (value, empty = 'Sin datos') => (value ? value : muted(empty))

const VIEW_COLUMNS = {
  gender: { header: 'Género', sort: (row) => row.gender, render: (row) => textOrMuted(row.gender) },
  localities: { header: 'Localidad', sort: (row) => row.locality, render: (row) => textOrMuted(row.locality) },
  education: {
    header: 'Nivel educativo',
    sort: (row) => EDUCATION_LABELS[row.education] ?? '',
    render: (row) => (row.education === null ? muted(NOT_APPLICABLE) : EDUCATION_LABELS[row.education] ?? row.education),
  },
  health_insurance: {
    header: 'Obra social',
    sort: healthInsuranceOf,
    render: (row) => (healthInsuranceOf(row) === null ? muted(NOT_APPLICABLE) : healthInsuranceOf(row)),
  },
  vaccination: {
    header: 'Vacunación',
    sort: (row) => row.vaccination ?? '',
    render: (row) => (row.vaccination ? <StatusBadge badge={VACCINATION_BADGES[row.vaccination]} size="md" /> : muted(NOT_APPLICABLE)),
  },
  documentation: {
    header: 'Estado documental',
    sort: (row) => row.documentation ?? '',
    render: (row) => (row.documentation ? <StatusBadge badge={DOCUMENTATION_BADGES[row.documentation]} size="md" /> : muted(NOT_APPLICABLE)),
  },
  seniority: {
    header: 'Antigüedad',
    sort: (row) => row.seniority,
    render: (row) => (row.seniority === null ? muted(NOT_APPLICABLE) : `${row.seniority} ${row.seniority === 1 ? 'año' : 'años'}`),
  },
  leagues: {
    header: 'Ligas',
    sort: leaguesOf,
    render: (row) => (leaguesOf(row) === null ? muted(NOT_APPLICABLE) : leaguesOf(row)),
  },
}

const BASE_SORT_VALUES = {
  name: fullName,
  role: (row) => ROLE_LABELS[row.role],
  age: (row) => row.age,
  fee: (row) => (row.debt === null ? -1 : Number(row.debt)),
}

function FeeCell({ debt }) {
  if (debt === null) return muted(NOT_APPLICABLE)
  if (Number(debt) > 0) return <StatusBadge badge={{ label: `Debe ${formatAmount(debt)}`, tono: 'error', icon: 'error' }} size="md" />
  return <StatusBadge badge={{ label: 'Al día', tono: 'ok', icon: 'check_circle' }} size="md" />
}

const messageFor = (row) => (contact) => (
  contact
    ? `Hola ${contact.nombre}, te escribimos desde el club por ${row.first_name}.`
    : `Hola ${row.first_name}, te escribimos desde el club.`
)

function SelectionNotice({ selection }) {
  return (
    <div className="mx-4 sm:mx-5 mt-3 flex flex-col sm:flex-row sm:items-center gap-3 px-4 py-3 rounded-lg bg-primary/5 border border-primary/20" role="status">
      <p className="flex-1 text-base text-on-surface">
        Mostrando <strong className="font-semibold">{selection.text}</strong>
        <span className="text-on-surface-variant tabular-nums"> · {peopleLabel(selection.count)}</span>
      </p>
      <div className="flex flex-wrap items-center gap-2">
        {selection.onPromote && (
          <button type="button" onClick={selection.onPromote} className={`${TEXT_BUTTON_CLASS} h-10 text-base`}>
            <span className="material-symbols-outlined text-[20px]" aria-hidden="true">filter_alt</span>
            Usar como filtro
          </button>
        )}
        <button type="button" onClick={selection.onClear} className={`${TEXT_BUTTON_CLASS} h-10 text-base`}>
          <span className="material-symbols-outlined text-[20px]" aria-hidden="true">close</span>
          Ver a todos
        </button>
      </div>
    </div>
  )
}

export default function PadronReportTable({ people, view, selection = null }) {
  const [query, setQuery] = useState('')
  const viewColumn = VIEW_COLUMNS[view] ?? null
  const sortValues = useMemo(() => (viewColumn ? { ...BASE_SORT_VALUES, view: viewColumn.sort } : BASE_SORT_VALUES), [viewColumn])
  const filtered = useMemo(
    () => people.filter((row) => matchesSearch(query, [row.first_name, row.last_name, row.dni])),
    [people, query],
  )
  const { ordenadas, orden, ordenarPor } = useOrdenTabla(filtered, sortValues, { columna: 'name', direccion: 'asc' })
  const { visibleRows, withPageReset, paginationProps } = usePagination(ordenadas)
  const sortAndReset = withPageReset(ordenarPor)
  const columnCount = viewColumn ? 7 : 6

  const header = (label, column, className = '') => (
    <SortableHeader className={`${HEADER_CLASS} ${className}`} etiqueta={label} columna={column} orden={orden} onOrdenar={sortAndReset} />
  )

  return (
    <section className={PANEL_CLASS} aria-labelledby="padron-report-list-title">
      <SectionHeading
        id="padron-report-list-title"
        icon="list_alt"
        title="Listado"
        className={PANEL_HEADING_CLASS}
        actions={<span className="text-base text-on-surface-variant tabular-nums">{peopleLabel(people.length)}</span>}
      />
      {selection && <SelectionNotice selection={selection} />}
      <div className="px-4 sm:px-5 py-3 flex flex-wrap items-center gap-3">
        <TableSearchInput
          value={query}
          onChange={withPageReset(setQuery)}
          placeholder="Buscar por nombre, apellido o DNI"
          label="Buscar en el listado"
        />
        {query && (
          <span className="text-base text-on-surface-variant tabular-nums">
            {formatCount(filtered.length)} de {formatCount(people.length)}
          </span>
        )}
      </div>

      <DataTable
        headerCase="title"
        headers={(
          <>
            {header('Nombre', 'name', 'pl-4 sm:pl-5')}
            {header('Rol', 'role', 'max-md:hidden')}
            {header('Edad', 'age', 'text-right max-lg:hidden')}
            {header('Cuota', 'fee', 'max-md:hidden')}
            {viewColumn && header(viewColumn.header, 'view')}
            <th className={`${HEADER_CLASS} pr-4 sm:pr-5 text-right`} scope="col">Acciones</th>
          </>
        )}
      >
        <TableMessageRow
          colSpan={columnCount}
          isEmpty={visibleRows.length === 0}
          emptyText="No hay personas que coincidan con la búsqueda."
        />
        {visibleRows.map((row) => (
          <tr key={row.persona_id} className="hover:bg-surface-container-low/70 transition-colors">
            <td className={`${CELL_CLASS} pl-4 sm:pl-5`}>
              <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
                <Link to={row.profile_url} className={`font-semibold text-on-surface ${ROW_LINK_CLASS}`} title={`Ver el perfil de ${fullName(row)}`}>
                  {fullName(row)}
                </Link>
                {!row.active && <InactiveTag>Inactivo</InactiveTag>}
                {isIncomplete(row) && <StatusBadge badge={{ label: 'Datos incompletos', tono: 'alerta', icon: 'error' }} size="md" />}
              </span>
              <span className="block text-sm text-on-surface-variant">DNI {formatDni(row.dni)}</span>
            </td>
            <td className={`${CELL_CLASS} max-md:hidden`}>
              <span className="block">{ROLE_LABELS[row.role]}</span>
              {row.categories.length > 0 && (
                <span className="block text-sm text-on-surface-variant">{row.categories.map((category) => category.name).join(', ')}</span>
              )}
            </td>
            <td className={`${CELL_CLASS} text-right tabular-nums max-lg:hidden`}>{row.age ?? muted('—')}</td>
            <td className={`${CELL_CLASS} max-md:hidden`}><FeeCell debt={row.debt} /></td>
            {viewColumn && <td className={CELL_CLASS}>{viewColumn.render(row)}</td>}
            <td className={`${CELL_CLASS} pr-4 sm:pr-5 text-right`}>
              <WhatsAppContactButton
                name={fullName(row)}
                phone={row.phone}
                minor={row.minor}
                contacts={row.contacts}
                messageFor={messageFor(row)}
              />
            </td>
          </tr>
        ))}
      </DataTable>

      <TablePagination id="padron-report-rows-per-page" {...paginationProps} />
    </section>
  )
}
