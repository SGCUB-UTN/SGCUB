import { useMemo, useState } from 'react'
import DataTable from '../shared/DataTable'
import RowIconButton, { RowIcon } from '../shared/RowIconButton'
import FilterSelect from '../shared/FilterSelect'
import { PANEL_CLASS } from '../shared/panel'
import SectionHeading from '../shared/SectionHeading'
import SortableHeader from '../shared/SortableHeader'
import StatusBadge from '../shared/StatusBadge'
import TableMessageRow from '../shared/TableMessageRow'
import TablePagination from '../shared/TablePagination'
import TableSearchInput from '../shared/TableSearchInput'
import TableTabs from '../shared/TableTabs'
import CancelQueueDialog from './CancelQueueDialog'
import { NOTIFICATION_BADGES, deliveryCounts, stateBadge } from './deliveryStates'

const ORIGEN_OPTIONS = [
  { value: '', label: 'Todos' },
  { value: 'MANUAL', label: 'Manuales' },
  { value: 'AUTOMATICA', label: 'Automáticos' },
]

const WITH_FAILURES = 'CON_FALLOS'

const hasFailures = (notif) => (notif.envios || []).some((envio) => envio.estado === 'FALLIDA')

function formatFechaHora(iso) {
  if (!iso) return '—'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso
  const fecha = date.toLocaleDateString('es-AR', { day: '2-digit', month: '2-digit', year: 'numeric' })
  const hora = date.toLocaleTimeString('es-AR', { hour: '2-digit', minute: '2-digit' })
  return `${fecha} ${hora}`
}

export default function HistorialComunicacionesTable({
  notificaciones = [],
  isLoading = false,
  loadError = false,
  onRetry,
  onViewDetail,
  onQueueChanged,
}) {
  const [search, setSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState('TODAS')
  const [origenFilter, setOrigenFilter] = useState('')
  const [orden, setOrden] = useState({ columna: 'fecha_creacion', direccion: 'desc' })
  const [page, setPage] = useState(1)
  const [rowsPerPage, setRowsPerPage] = useState(25)
  const [cancelTarget, setCancelTarget] = useState(null)

  const tabOptions = useMemo(() => {
    const count = (estado) => notificaciones.filter((n) => n.estado === estado).length
    return [
      { value: 'TODAS', label: 'Todas', count: notificaciones.length },
      { value: 'PROGRAMADA', label: 'En cola', count: count('PROGRAMADA') },
      { value: 'ENVIADA', label: 'Enviadas', count: count('ENVIADA') },
      { value: WITH_FAILURES, label: 'Con fallos', count: notificaciones.filter(hasFailures).length },
      { value: 'CANCELADA', label: 'Canceladas', count: count('CANCELADA') },
    ]
  }, [notificaciones])

  const filtered = useMemo(() => {
    const query = search.trim().toLowerCase()
    return notificaciones.filter((notif) => {
      if (statusFilter === WITH_FAILURES ? !hasFailures(notif) : statusFilter !== 'TODAS' && notif.estado !== statusFilter) {
        return false
      }
      if (origenFilter && notif.origen !== origenFilter) {
        return false
      }
      const envios = notif.envios || []
      if (!query) return true
      const matchText =
        (notif.titulo || '').toLowerCase().includes(query) ||
        (notif.asunto || '').toLowerCase().includes(query) ||
        (notif.contenido || '').toLowerCase().includes(query) ||
        envios.some(
          (e) =>
            (e.socio_nombre || '').toLowerCase().includes(query) ||
            (e.socio_dni || '').toLowerCase().includes(query) ||
            (e.destinatario_contacto || '').toLowerCase().includes(query)
        )
      return matchText
    })
  }, [notificaciones, search, statusFilter, origenFilter])

  const sorted = useMemo(() => {
    const copy = [...filtered]
    const factor = orden.direccion === 'asc' ? 1 : -1
    copy.sort((a, b) => {
      if (orden.columna === 'fecha_creacion') {
        return (new Date(a.fecha_creacion || 0) - new Date(b.fecha_creacion || 0)) * factor
      }
      if (orden.columna === 'asunto') {
        const textA = (a.asunto || a.titulo || '').toLowerCase()
        const textB = (b.asunto || b.titulo || '').toLowerCase()
        return textA.localeCompare(textB, 'es') * factor
      }
      if (orden.columna === 'destinatarios') {
        return ((a.envios?.length || 0) - (b.envios?.length || 0)) * factor
      }
      if (orden.columna === 'estado') {
        return (a.estado || '').localeCompare(b.estado || '', 'es') * factor
      }
      return 0
    })
    return copy
  }, [filtered, orden])

  const totalPages = Math.max(1, Math.ceil(sorted.length / rowsPerPage))
  const currentPage = Math.min(page, totalPages)
  const paginated = sorted.slice((currentPage - 1) * rowsPerPage, currentPage * rowsPerPage)
  const canCancel = paginated.some((notif) => notif.estado === 'PROGRAMADA')

  const handleSort = (columna) => {
    setOrden((current) => ({
      columna,
      direccion: current.columna === columna && current.direccion === 'asc' ? 'desc' : 'asc',
    }))
    setPage(1)
  }

  return (
    <section className={PANEL_CLASS} aria-labelledby="historial-comunicaciones-title">
      <SectionHeading
        id="historial-comunicaciones-title"
        icon="history"
        title="Historial de emails"
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <FilterSelect
              etiqueta="Origen:"
              value={origenFilter}
              onChange={(event) => {
                setOrigenFilter(event.target.value)
                setPage(1)
              }}
              className="bg-surface-container-low border border-outline-variant/40 rounded text-sm text-on-surface"
            >
              {ORIGEN_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </FilterSelect>
            <TableSearchInput
              value={search}
              onChange={(val) => {
                setSearch(val)
                setPage(1)
              }}
              label="Buscar en historial de notificaciones"
              placeholder="Buscar por asunto, socio o email..."
              className="w-64 sm:w-72"
            />
          </div>
        }
      />

      <TableTabs
        id="historial-comunicaciones-tabs"
        label="Filtrar notificaciones por estado"
        options={loadError ? tabOptions.map((option) => ({ ...option, count: null })) : tabOptions}
        value={statusFilter}
        onChange={(id) => {
          setStatusFilter(id)
          setPage(1)
        }}
      />

      <DataTable
        headers={
          <>
            <SortableHeader className="py-3 px-4 w-44 whitespace-nowrap" etiqueta="Fecha" columna="fecha_creacion" orden={orden} onOrdenar={handleSort} />
            <SortableHeader className="py-3 px-4" etiqueta="Asunto" columna="asunto" orden={orden} onOrdenar={handleSort} />
            <SortableHeader className="py-3 px-4 w-40 whitespace-nowrap text-right max-sm:hidden" etiqueta="Destinatarios" columna="destinatarios" orden={orden} onOrdenar={handleSort} />
            <SortableHeader className="py-3 px-4 w-36 whitespace-nowrap" etiqueta="Estado" columna="estado" orden={orden} onOrdenar={handleSort} />
            {canCancel && (
              <th scope="col" className="py-3 px-4 w-16">
                <span className="sr-only">Acciones</span>
              </th>
            )}
          </>
        }
      >
        <TableMessageRow
          colSpan={canCancel ? 5 : 4}
          isLoading={isLoading}
          isEmpty={loadError || paginated.length === 0}
          error={loadError}
          loadingText="Cargando el historial de emails..."
          errorText="No se pudo cargar el historial de emails."
          onRetry={onRetry}
          emptyText={
            notificaciones.length === 0
              ? 'Todavía no se envió ningún comunicado.'
              : 'No se encontraron notificaciones con los filtros aplicados.'
          }
        />
        {!isLoading && !loadError && paginated.map((notif) => {
          const counts = deliveryCounts(notif.envios || [])
          const badge = stateBadge(NOTIFICATION_BADGES, notif.estado)
          const partialFailures = notif.estado !== 'FALLIDA' && counts.fallidos > 0

          return (
            <tr
              key={notif.id}
              onClick={() => onViewDetail?.(notif)}
              onKeyDown={(event) => {
                if (event.key === 'Enter' || event.key === ' ') {
                  event.preventDefault()
                  onViewDetail?.(notif)
                }
              }}
              tabIndex={0}
              title="Hacé clic para ver el detalle del comunicado"
              className="hover:bg-surface-container-low/70 transition-colors cursor-pointer group focus-visible:outline-none focus-visible:bg-surface-container-low focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-primary/60"
            >
              <td className="py-3 px-4 whitespace-nowrap text-sm tabular-nums text-on-surface-variant">
                {formatFechaHora(notif.fecha_creacion)}
              </td>
              <td className="py-3 px-4 max-w-md">
                <p className="font-semibold text-on-surface group-hover:text-primary transition-colors truncate">
                  {notif.asunto || notif.titulo || 'Sin asunto'}
                </p>
              </td>
              <td className="py-3 px-4 text-right tabular-nums text-on-surface max-sm:hidden">
                {counts.total.toLocaleString('es-AR')}
              </td>
              <td className="py-3 px-4 whitespace-nowrap">
                <StatusBadge badge={badge} />
                {partialFailures && (
                  <p className="mt-1 text-sm font-medium text-error tabular-nums">
                    {counts.fallidos === 1 ? '1 fallido' : `${counts.fallidos} fallidos`}
                  </p>
                )}
              </td>
              {canCancel && (
                <td className="py-2 px-4 text-right">
                  {counts.enCola > 0 && (
                    <RowIconButton
                      tone="danger"
                      label={`Cancelar los emails en cola de “${notif.asunto || notif.titulo || 'Sin asunto'}”`}
                      onClick={() =>
                        setCancelTarget({
                          notificationId: notif.id,
                          subject: notif.asunto || notif.titulo || 'Sin asunto',
                          count: counts.enCola,
                        })
                      }
                    >
                      <RowIcon name="cancel_schedule_send" />
                    </RowIconButton>
                  )}
                </td>
              )}
            </tr>
          )
        })}
      </DataTable>

      {!isLoading && !loadError && sorted.length > 0 && (
        <TablePagination
          page={currentPage}
          totalPages={totalPages}
          rowsPerPage={rowsPerPage}
          onPageChange={setPage}
          onRowsPerPageChange={(newSize) => {
            setRowsPerPage(newSize)
            setPage(1)
          }}
        />
      )}

      {cancelTarget && (
        <CancelQueueDialog
          target={cancelTarget}
          onClose={() => setCancelTarget(null)}
          onCancelled={(updated) => onQueueChanged?.(updated)}
          onStale={() => onQueueChanged?.()}
        />
      )}
    </section>
  )
}
