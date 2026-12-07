import { useCallback, useEffect, useMemo, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { getComunicacionesKPIs, getContactosMail, getHistorialNotificaciones } from '../api/comunicaciones'
import { getSocios } from '../api/socios'
import ComunicacionesKPIs from '../components/comunicaciones/ComunicacionesKPIs'
import { deliveryBreakdown, deliveryCounts } from '../components/comunicaciones/deliveryStates'
import { EMAIL_NEW_PATH, emailDetailPath } from '../components/comunicaciones/emailRoutes'
import { mailContactsMap } from '../components/comunicaciones/mailContacts'
import ExcludedListModal from '../components/comunicaciones/ExcludedListModal'
import HistorialComunicacionesTable from '../components/comunicaciones/HistorialComunicacionesTable'
import { PrimaryButton, SecondaryButton } from '../components/personas/tabs/parts'
import PageHeader from '../components/shared/PageHeader'
import { PANEL_BODY_CLASS, PANEL_CLASS } from '../components/shared/panel'
import {
  HeadingSkeleton,
  LineSkeletons,
  RingSkeleton,
  SkeletonBlock,
  SkeletonStatus,
  TableSkeletonRows,
} from '../components/shared/Skeleton'

function DashboardSkeleton() {
  return (
    <SkeletonStatus label="Cargando panel de comunicaciones..." className="flex flex-col gap-5">
      <div className={PANEL_CLASS}>
        <HeadingSkeleton withAction />
        <div className={`${PANEL_BODY_CLASS} grid grid-cols-1 sm:grid-cols-3 gap-6`}>
          {[0, 1].map((idx) => (
            <div key={idx} className="flex items-center gap-4">
              <RingSkeleton size={112} stroke={14} />
              <LineSkeletons count={3} className="flex-1 flex flex-col gap-3" />
            </div>
          ))}
          <div className="flex flex-col gap-3">
            <SkeletonBlock soft className="h-3.5 w-36" />
            <LineSkeletons count={2} className="flex flex-col gap-3" />
          </div>
        </div>
      </div>
      <div className={PANEL_CLASS}>
        <HeadingSkeleton withAction />
        <table className="w-full">
          <tbody>
            <TableSkeletonRows colSpan={6} animated={false} />
          </tbody>
        </table>
      </div>
    </SkeletonStatus>
  )
}

const FLASH_TONES = {
  info: 'bg-primary-fixed/30 border-primary/20 text-primary',
  error: 'bg-error-container/40 border-error/30 text-error',
  ok: 'bg-surface-container-low border-outline-variant/40 text-primary',
}

function flashSummary(notificacion) {
  const subject = notificacion.asunto || notificacion.titulo
  const counts = deliveryCounts(notificacion.envios)
  const breakdown = deliveryBreakdown(counts)
  if (counts.enCola > 0) {
    return {
      tone: 'info',
      icon: 'schedule',
      title: `"${subject}" quedó en cola para ${counts.enCola} ${counts.enCola === 1 ? 'destinatario' : 'destinatarios'}`,
      detail: `Los emails salen de a tandas según el cupo diario de Gmail.${counts.fallidos > 0 ? ` ${counts.fallidos} sin email válido no se van a enviar.` : ''}`,
    }
  }
  if (counts.enviados === 0) {
    return { tone: 'error', icon: 'error', title: `"${subject}" no se pudo enviar`, detail: breakdown }
  }
  return { tone: 'ok', icon: 'check_circle', title: `"${subject}" se registró`, detail: breakdown }
}

export default function HistorialComunicaciones() {
  const navigate = useNavigate()
  const location = useLocation()
  const initialFlash = location.state?.flashResult || null

  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState('')
  const [kpis, setKpis] = useState(null)
  const [notificaciones, setNotificaciones] = useState([])
  const [historyError, setHistoryError] = useState(false)
  const [historyLoading, setHistoryLoading] = useState(false)
  const [socios, setSocios] = useState([])
  const [mailContacts, setMailContacts] = useState(null)
  const [isExcludedOpen, setIsExcludedOpen] = useState(false)
  const [flashResult, setFlashResult] = useState(initialFlash)

  const fetchDashboardData = useCallback(async () => {
    setIsLoading(true)
    setError('')
    try {
      const [kpisRes, notifRes, sociosRes, contactsRes] = await Promise.allSettled([
        getComunicacionesKPIs(),
        getHistorialNotificaciones(),
        getSocios(),
        getContactosMail(),
      ])

      if (kpisRes.status === 'fulfilled') {
        setKpis(kpisRes.value)
      }
      const historyLoaded = notifRes.status === 'fulfilled' && Array.isArray(notifRes.value)
      setHistoryError(!historyLoaded)
      if (historyLoaded) {
        setNotificaciones(notifRes.value)
      }
      if (sociosRes.status === 'fulfilled' && Array.isArray(sociosRes.value)) {
        setSocios(sociosRes.value)
      }
      if (contactsRes.status === 'fulfilled' && Array.isArray(contactsRes.value)) {
        setMailContacts(mailContactsMap(contactsRes.value))
      }
      if (kpisRes.status === 'rejected' && notifRes.status === 'rejected') {
        setError('No se pudo cargar la información del panel de comunicaciones.')
      }
    } catch {
      setError('No se pudo cargar la información del panel de comunicaciones.')
    } finally {
      setIsLoading(false)
    }
  }, [])

  useEffect(() => {
    fetchDashboardData()
  }, [fetchDashboardData])

  const retryHistory = useCallback(async () => {
    setHistoryLoading(true)
    try {
      const data = await getHistorialNotificaciones()
      if (!Array.isArray(data)) throw new Error('Respuesta inválida')
      setNotificaciones(data)
      setHistoryError(false)
    } catch {
      setHistoryError(true)
    } finally {
      setHistoryLoading(false)
    }
  }, [])

  const handleQueueChanged = useCallback((updated) => {
    getComunicacionesKPIs().then(setKpis).catch(() => {})
    if (updated) {
      setNotificaciones((current) => current.map((notif) => (notif.id === updated.id ? updated : notif)))
      return
    }
    retryHistory()
  }, [retryHistory])

  const sociosSinEmail = useMemo(() => {
    return socios.filter((s) => {
      const isActivo = !s.estado_administrativo_nombre || s.estado_administrativo_nombre === 'Activo'
      if (!isActivo) return false
      if (mailContacts) return !mailContacts.get(String(s.socio_id || s.id))
      return !(s.email && s.email.includes('@'))
    })
  }, [socios, mailContacts])

  const computedKpis = useMemo(() => {
    if (kpis) return kpis
    const totalNotif = notificaciones.length
    const emails = notificaciones.flatMap((n) => n.envios || []).filter((e) => e.canal === 'MAIL')
    return {
      envios_mes: totalNotif,
      notificaciones_totales: totalNotif,
      por_canal: {
        mail_enviados: emails.filter((e) => e.estado === 'ENVIADA').length,
        mail_fallidos: emails.filter((e) => e.estado === 'FALLIDA').length,
      },
      cobertura: { sin_email: sociosSinEmail.length },
    }
  }, [kpis, notificaciones, sociosSinEmail])

  const flash = flashResult ? flashSummary(flashResult) : null

  return (
    <div className="flex flex-col gap-5">
      <PageHeader
        breadcrumb={[{ label: 'Comunicaciones' }, { label: 'Email' }]}
        title="Email"
        subtitle="Estado de los envíos por email, cupo diario e historial de comunicados."
        actions={
          <PrimaryButton
            type="button"
            icon="send"
            onClick={() => navigate(EMAIL_NEW_PATH)}
          >
            Nuevo envío
          </PrimaryButton>
        }
      />

      {flash && (
        <div
          role="status"
          className={`p-4 rounded-lg border flex flex-wrap items-center justify-between gap-3 ${FLASH_TONES[flash.tone]}`}
        >
          <div className="flex items-start gap-3 min-w-0">
            <span className="material-symbols-outlined shrink-0" style={{ fontSize: 22 }} aria-hidden="true">
              {flash.icon}
            </span>
            <div className="min-w-0 text-on-surface">
              <p className="font-semibold">{flash.title}</p>
              {flash.detail && <p className="text-base text-on-surface-variant mt-0.5">{flash.detail}</p>}
            </div>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            <SecondaryButton
              type="button"
              icon="visibility"
              onClick={() => navigate(emailDetailPath(flashResult.id))}
            >
              Ver detalle
            </SecondaryButton>
            <button
              type="button"
              onClick={() => setFlashResult(null)}
              className="p-1.5 rounded-lg text-on-surface-variant hover:text-on-surface cursor-pointer"
              aria-label="Cerrar aviso"
            >
              <span className="material-symbols-outlined text-[18px]" aria-hidden="true">close</span>
            </button>
          </div>
        </div>
      )}

      {error && (
        <div
          role="alert"
          className="p-4 bg-error-container/40 border border-error/20 rounded-md text-base text-on-error-container"
        >
          {error}
        </div>
      )}

      {isLoading ? (
        <DashboardSkeleton />
      ) : (
        <>
          <ComunicacionesKPIs
            kpis={computedKpis}
            onOpenExcluded={() => setIsExcludedOpen(true)}
          />
          <HistorialComunicacionesTable
            notificaciones={notificaciones}
            isLoading={historyLoading}
            loadError={historyError}
            onRetry={retryHistory}
            onViewDetail={(notif) => navigate(emailDetailPath(notif.id))}
            onQueueChanged={handleQueueChanged}
          />
        </>
      )}

      <ExcludedListModal
        isOpen={isExcludedOpen}
        onClose={() => setIsExcludedOpen(false)}
        excludedList={sociosSinEmail}
        title="Socios activos sin email"
        description="No reciben los avisos por email. Cargá el email en la ficha de cada socio."
      />
    </div>
  )
}
