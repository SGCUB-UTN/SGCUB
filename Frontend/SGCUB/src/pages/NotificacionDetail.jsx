import { useEffect, useMemo, useState } from 'react'
import { EMAIL_PATH } from '../components/comunicaciones/emailRoutes'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { getNotificacionById } from '../api/comunicaciones'
import CancelQueueDialog from '../components/comunicaciones/CancelQueueDialog'
import { hasVariables } from '../components/comunicaciones/mailVariables'
import VariableText from '../components/comunicaciones/VariableText'
import { formatDni } from '../components/personas/format'
import { SecondaryButton } from '../components/personas/tabs/parts'
import DataTable from '../components/shared/DataTable'
import RowIconButton, { RowIcon } from '../components/shared/RowIconButton'
import PageHeader from '../components/shared/PageHeader'
import { PANEL_BODY_CLASS, PANEL_CLASS } from '../components/shared/panel'
import SectionHeading from '../components/shared/SectionHeading'
import { HeadingSkeleton, LineSkeletons, SkeletonStatus, TableSkeletonRows } from '../components/shared/Skeleton'
import StatusBadge from '../components/shared/StatusBadge'
import TableMessageRow from '../components/shared/TableMessageRow'
import TablePagination from '../components/shared/TablePagination'
import TableSearchInput from '../components/shared/TableSearchInput'
import TableTabs from '../components/shared/TableTabs'
import { DELIVERY_BADGES, NOTIFICATION_BADGES, deliveryCounts, deliveryDetail, stateBadge } from '../components/comunicaciones/deliveryStates'

const REFRESH_INTERVAL_MS = 30000

function formatFechaCompleta(iso) {
  if (!iso) return '—'
  try {
    const d = new Date(iso)
    const fecha = d.toLocaleDateString('es-AR', {
      day: '2-digit',
      month: '2-digit',
      year: 'numeric',
    })
    const hora = d.toLocaleTimeString('es-AR', {
      hour: '2-digit',
      minute: '2-digit',
    })
    return `${fecha} · ${hora}`
  } catch {
    return iso
  }
}

function SummaryRow({ label, last = false, children }) {
  return (
    <div className={`flex items-center justify-between gap-3 py-1 ${last ? '' : 'border-b border-outline-variant/20'}`}>
      <span className="text-on-surface-variant font-medium">{label}</span>
      {children}
    </div>
  )
}

export default function NotificacionDetail() {
  const { id } = useParams()
  const navigate = useNavigate()

  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState('')
  const [notificacion, setNotificacion] = useState(null)

  const [tab, setTab] = useState('TODOS')
  const [search, setSearch] = useState('')
  const [page, setPage] = useState(1)
  const [rowsPerPage, setRowsPerPage] = useState(25)
  const [cancelTarget, setCancelTarget] = useState(null)

  useEffect(() => {
    let active = true
    setIsLoading(true)
    setError('')

    getNotificacionById(id)
      .then((data) => {
        if (!active) return
        setNotificacion(data)
      })
      .catch((err) => {
        if (!active) return
        setError(
          err?.response?.data?.detail ||
          'No se pudo encontrar o cargar el detalle de la notificación solicitada.'
        )
      })
      .finally(() => {
        if (active) setIsLoading(false)
      })

    return () => {
      active = false
    }
  }, [id])

  const inQueue = notificacion?.estado === 'PROGRAMADA'

  useEffect(() => {
    if (!inQueue) return undefined
    const timer = setInterval(() => {
      getNotificacionById(id).then(setNotificacion).catch(() => {})
    }, REFRESH_INTERVAL_MS)
    return () => clearInterval(timer)
  }, [id, inQueue])

  const reload = () => getNotificacionById(id).then(setNotificacion).catch(() => {})

  const envios = useMemo(() => notificacion?.envios || [], [notificacion])

  const metrics = useMemo(
    () => deliveryCounts(envios),
    [envios]
  )

  const tabsOptions = useMemo(
    () => [
      { value: 'TODOS', label: 'Todos', count: metrics.total },
      { value: 'PROGRAMADA', label: 'En cola', count: metrics.enCola },
      { value: 'ENVIADA', label: 'Enviados', count: metrics.enviados },
      { value: 'FALLIDA', label: 'Fallidos', count: metrics.fallidos },
      { value: 'CANCELADA', label: 'Cancelados', count: metrics.cancelados },
    ],
    [metrics]
  )

  const filteredEnvios = useMemo(() => {
    const q = search.trim().toLowerCase()
    return envios.filter((e) => {
      if (tab !== 'TODOS' && e.estado !== tab) return false
      if (!q) return true
      return (
        (e.socio_nombre || '').toLowerCase().includes(q) ||
        (e.socio_dni || '').toLowerCase().includes(q) ||
        (e.destinatario_contacto || '').toLowerCase().includes(q)
      )
    })
  }, [envios, tab, search])

  const totalPages = Math.max(1, Math.ceil(filteredEnvios.length / rowsPerPage))
  const currentPage = Math.min(page, totalPages)
  const paginatedEnvios = filteredEnvios.slice((currentPage - 1) * rowsPerPage, currentPage * rowsPerPage)

  if (isLoading) {
    return (
      <div className="flex flex-col gap-5">
        <PageHeader
          breadcrumb={[
            { label: 'Comunicaciones' },
            { label: 'Email', to: EMAIL_PATH },
            { label: 'Cargando...' },
          ]}
          title="Detalle de notificación"
        />
        <SkeletonStatus label="Cargando detalle de la notificación..." className="flex flex-col gap-5">
          <div className={PANEL_CLASS}>
            <HeadingSkeleton />
            <div className={PANEL_BODY_CLASS}>
              <LineSkeletons count={3} className="flex flex-col gap-3" />
            </div>
          </div>
          <div className={PANEL_CLASS}>
            <HeadingSkeleton withAction />
            <table className="w-full">
              <tbody>
                <TableSkeletonRows colSpan={5} animated={false} />
              </tbody>
            </table>
          </div>
        </SkeletonStatus>
      </div>
    )
  }

  if (error || !notificacion) {
    return (
      <div className="flex flex-col gap-5">
        <PageHeader
          breadcrumb={[
            { label: 'Comunicaciones' },
            { label: 'Email', to: EMAIL_PATH },
            { label: 'Error' },
          ]}
          title="Notificación no encontrada"
          actions={
            <SecondaryButton icon="arrow_back" onClick={() => navigate(EMAIL_PATH)}>
              Volver a Email
            </SecondaryButton>
          }
        />
        <div className="p-4 bg-error-container/40 border border-error/20 rounded-md text-base text-on-error-container" role="alert">
          {error || 'No se encontró la notificación seleccionada.'}
        </div>
      </div>
    )
  }

  const badge = stateBadge(NOTIFICATION_BADGES, notificacion.estado)
  const subject = notificacion.asunto || notificacion.titulo || `Comunicado #${notificacion.id}`
  const canCancel = metrics.enCola > 0
  const columns = canCancel ? 5 : 4

  const emisor = notificacion.usuario_nombre || 'Sistema'

  return (
    <div className="flex flex-col gap-5">
      <PageHeader
        breadcrumb={[
          { label: 'Comunicaciones' },
          { label: 'Email', to: EMAIL_PATH },
          { label: `Comunicado #${notificacion.id}` },
        ]}
        title={notificacion.asunto || notificacion.titulo || `Comunicado #${notificacion.id}`}
        subtitle={`Creado el ${formatFechaCompleta(notificacion.fecha_creacion)} · Responsable: ${emisor}`}
        actions={
          <SecondaryButton
            type="button"
            icon="arrow_back"
            onClick={() => navigate(EMAIL_PATH)}
          >
            Volver a Email
          </SecondaryButton>
        }
      />

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5 items-start">
        <section className={`lg:col-span-2 ${PANEL_CLASS}`} aria-labelledby="mensaje-notif-title">
          <SectionHeading
            id="mensaje-notif-title"
            icon="mail"
            title="Contenido del comunicado"
            actions={
              <div className="flex items-center gap-2">
                <StatusBadge badge={badge} />
              </div>
            }
          />
          <div className={`${PANEL_BODY_CLASS} flex flex-col gap-4`}>
            <div>
              <span className="text-sm font-semibold uppercase tracking-wider text-on-surface-variant block mb-1">
                Asunto
              </span>
              <p className="text-base font-bold text-on-surface">
                <VariableText text={notificacion.asunto || notificacion.titulo || 'Sin asunto'} />
              </p>
            </div>

            <div>
              <span className="text-sm font-semibold uppercase tracking-wider text-on-surface-variant block mb-1.5">
                Mensaje
              </span>
              <div className="p-4 rounded-lg bg-surface-container-low border border-outline-variant/40 text-base text-on-surface whitespace-pre-wrap leading-relaxed">
                {notificacion.contenido ? <VariableText text={notificacion.contenido} /> : '—'}
              </div>
              {hasVariables(notificacion.asunto, notificacion.contenido) && (
                <p className="mt-2 text-sm text-on-surface-variant">
                  Lo resaltado se completó con los datos de cada destinatario.
                </p>
              )}
            </div>
          </div>
        </section>

        <section className={PANEL_CLASS} aria-labelledby="resumen-envio-title">
          <SectionHeading
            id="resumen-envio-title"
            icon="analytics"
            title="Resumen del envío"
          />
          <div className={`${PANEL_BODY_CLASS} flex flex-col gap-3.5 text-base`}>
            {inQueue && (
              <p className="flex items-start gap-2 rounded-md bg-primary-fixed/30 px-3 py-2 text-on-surface">
                <span className="material-symbols-outlined text-primary shrink-0" style={{ fontSize: 20 }} aria-hidden="true">schedule</span>
                <span>Los emails salen de a tandas según el cupo diario de Gmail. Esta página se actualiza sola.</span>
              </p>
            )}
            <SummaryRow label="Estado">
              <StatusBadge badge={badge} />
            </SummaryRow>
            <SummaryRow label="Creado por">
              <span className="font-semibold text-on-surface">{emisor}</span>
            </SummaryRow>
            <SummaryRow label="Creado el">
              <span className="font-semibold text-on-surface tabular-nums">{formatFechaCompleta(notificacion.fecha_creacion)}</span>
            </SummaryRow>
            <SummaryRow label="Destinatarios">
              <span className="font-bold text-on-surface tabular-nums">{metrics.total}</span>
            </SummaryRow>
            <SummaryRow label="Enviados">
              <span className="font-bold text-on-surface tabular-nums">{metrics.enviados}</span>
            </SummaryRow>
            {metrics.enCola > 0 && (
              <SummaryRow label="En cola">
                <span className="font-bold text-primary tabular-nums">{metrics.enCola}</span>
              </SummaryRow>
            )}
            <SummaryRow label="Fallidos" last={metrics.cancelados === 0}>
              <span className={`font-bold tabular-nums ${metrics.fallidos > 0 ? 'text-error' : 'text-on-surface'}`}>{metrics.fallidos}</span>
            </SummaryRow>
            {metrics.cancelados > 0 && (
              <SummaryRow label="Cancelados" last>
                <span className="font-bold text-on-surface tabular-nums">{metrics.cancelados}</span>
              </SummaryRow>
            )}
            {canCancel && (
              <SecondaryButton
                icon="cancel_schedule_send"
                className="justify-center"
                onClick={() => setCancelTarget({ notificationId: notificacion.id, subject, count: metrics.enCola })}
              >
                {metrics.enCola === 1 ? 'Cancelar el email en cola' : `Cancelar los ${metrics.enCola} emails en cola`}
              </SecondaryButton>
            )}
          </div>
        </section>
      </div>

      <section className={PANEL_CLASS} aria-labelledby="destinatarios-tabla-title">
        <SectionHeading
          id="destinatarios-tabla-title"
          icon="group"
          title={`Destinatarios (${metrics.total})`}
          actions={
            <TableSearchInput
              value={search}
              onChange={(val) => {
                setSearch(val)
                setPage(1)
              }}
              label="Buscar por destinatario o contacto"
              placeholder="Buscar por socio, DNI o contacto..."
              className="w-64 sm:w-72"
            />
          }
        />

        <TableTabs
          id="notificacion-destinatarios-tabs"
          label="Filtrar destinatarios por resultado"
          options={tabsOptions}
          value={tab}
          onChange={(newTab) => {
            setTab(newTab)
            setPage(1)
          }}
        />

        <DataTable
          headers={
            <>
              <th scope="col" className="py-3 px-4">Destinatario</th>
              <th scope="col" className="py-3 px-4">Email</th>
              <th scope="col" className="py-3 px-4">Estado</th>
              <th scope="col" className="py-3 px-4">Detalle</th>
              {canCancel && (
                <th scope="col" className="py-3 px-4 w-16">
                  <span className="sr-only">Acciones</span>
                </th>
              )}
            </>
          }
        >
          <TableMessageRow
            colSpan={columns}
            isEmpty={paginatedEnvios.length === 0}
            emptyText={
              envios.length === 0
                ? 'No se registraron destinatarios asociados a esta notificación.'
                : 'No se encontraron destinatarios con el filtro aplicado.'
            }
          />

          {paginatedEnvios.map((envio) => {
            const contactoDisplay = envio.destinatario_contacto || 'Sin email'

            const envioBadge = stateBadge(DELIVERY_BADGES, envio.estado)
            const detail = deliveryDetail(envio)

            return (
              <tr key={envio.id} className="hover:bg-surface-container-low/50 transition-colors">
                <td className="py-3 px-4">
                  {envio.socio ? (
                    <Link
                      to={`/padron/socios/${envio.socio}`}
                      className="font-semibold text-primary hover:underline"
                    >
                      {envio.socio_nombre || `Socio #${envio.socio}`}
                    </Link>
                  ) : (
                    <span className="font-semibold text-on-surface">
                      {envio.socio_nombre || 'Destinatario'}
                    </span>
                  )}
                  <p className="text-sm text-on-surface-variant tabular-nums mt-0.5">
                    {envio.socio_dni ? `DNI ${formatDni(envio.socio_dni)}` : ''}
                    {envio.socio_numero ? ` · Socio #${envio.socio_numero}` : ''}
                  </p>
                </td>
                <td className="py-3 px-4 text-sm font-mono text-on-surface">
                  {contactoDisplay}
                </td>
                <td className="py-3 px-4 whitespace-nowrap">
                  <StatusBadge badge={envioBadge} />
                </td>
                <td className="py-3 px-4 text-sm max-w-sm">
                  <span title={detail.title} className={detail.tone === 'error' ? 'text-error font-medium' : 'text-on-surface-variant'}>
                    {detail.text}
                  </span>
                </td>
                {canCancel && (
                  <td className="py-2 px-4 text-right">
                    {envio.estado === 'PROGRAMADA' && (
                      <RowIconButton
                        tone="danger"
                        label={`Cancelar el email a ${envio.socio_nombre || 'este destinatario'}`}
                        onClick={() => setCancelTarget({ notificationId: notificacion.id, subject, count: 1, envio })}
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

        {filteredEnvios.length > 0 && (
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
      </section>

      {cancelTarget && (
        <CancelQueueDialog
          target={cancelTarget}
          onClose={() => setCancelTarget(null)}
          onCancelled={setNotificacion}
          onStale={reload}
        />
      )}
    </div>
  )
}
