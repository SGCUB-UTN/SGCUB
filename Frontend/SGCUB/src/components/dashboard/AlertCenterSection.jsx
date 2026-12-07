import { Link } from 'react-router-dom'
import { formatCount, formatDateTime } from '../cuota/cuotaPeriod'
import { PANEL_CLASS, PANEL_HEADING_CLASS as HEADING_CLASS } from '../shared/panel'
import { formatFileSize } from '../shared/fileSize'
import { formatPeriod } from '../shared/periodFormat'
import SectionHeading from '../shared/SectionHeading'
import { HeadingSkeleton, SkeletonBlock, SkeletonStatus } from '../shared/Skeleton'
import { TONOS_BADGE } from '../shared/statusTones'
import { formatPauseEnd, waitingForQuota } from '../comunicaciones/mailOutlook'
import { EMAIL_PATH } from '../comunicaciones/emailRoutes'

const TONES = {
  error: { icon: 'error', iconClass: 'text-error', badge: TONOS_BADGE.error },
  warning: { icon: 'warning', iconClass: 'text-amber-700', badge: TONOS_BADGE.alerta },
  success: { icon: 'check_circle', iconClass: 'text-emerald-700', badge: TONOS_BADGE.ok },
  neutral: { icon: 'info', iconClass: 'text-outline', badge: TONOS_BADGE.neutro },
}

const BADGE_CLASS = 'shrink-0 inline-flex items-center px-2.5 py-0.5 rounded-full text-sm font-semibold tabular-nums'

const summaryTone = (rows) => {
  if (rows.some((row) => row.tone === 'error')) return TONES.error
  if (rows.some((row) => row.tone === 'warning')) return TONES.warning
  return TONES.success
}

const NEEDS_ACTION = new Set(['error', 'warning'])
const AUTOMATIONS = { to: '/automatizaciones' }

function categoriesRow(updated, year) {
  if (updated) return null
  return {
    key: 'categories',
    title: 'Actualizar las categorías',
    description: `Todavía no se actualizaron las categorías al año ${year}.`,
    tone: 'warning',
    status: 'Pendiente',
    ...AUTOMATIONS,
  }
}

function recategorizationRow(recategorization, year) {
  if (!recategorization.executed) {
    return {
      key: 'recategorization',
      title: 'Recategorización anual',
      description: `Todavía no se ejecutó la recategorización automática de ${year}.`,
      tone: 'warning',
      status: 'Pendiente',
      ...AUTOMATIONS,
    }
  }
  if (recategorization.status === 'revision_pendiente') {
    return {
      key: 'recategorization',
      title: 'Recategorización anual',
      description: `La recategorización de ${year} tiene resultados por revisar.`,
      tone: 'warning',
      status: 'Por revisar',
      to: '/automatizaciones/recategorizacion',
    }
  }
  if (recategorization.status === 'en_curso') {
    return {
      key: 'recategorization',
      title: 'Recategorización anual',
      description: `La recategorización de ${year} se está ejecutando.`,
      tone: 'neutral',
      status: 'En curso',
      ...AUTOMATIONS,
    }
  }
  return null
}

function generationRow(generation) {
  const base = { key: 'generation', title: 'Generación automática de cuotas', to: '/finanzas/cuotas' }
  if (!generation) {
    return { ...base, description: 'Todavía no hay ejecuciones automáticas registradas.', tone: 'neutral', status: 'Sin ejecuciones' }
  }
  const when = `${formatPeriod(generation.period)} · ${formatDateTime(generation.executed_at)}`
  if (generation.successful) {
    return { ...base, description: `Última ejecución: ${when}.`, tone: 'success', status: 'Correcta' }
  }
  return { ...base, description: generation.summary || `La ejecución de ${when} falló.`, tone: 'error', status: 'Con errores' }
}

function mailRow(failures, queue) {
  const base = { key: 'mails', title: 'Envío automático de emails', to: EMAIL_PATH }
  if (queue?.pausado_hasta) {
    return {
      ...base,
      description: `El envío está pausado hasta el ${formatPauseEnd(queue.pausado_hasta)}. ${(queue.motivo_pausa || '').replace(/([^.])$/, '$1.')} Los emails quedan en cola y salen cuando se reanude.`,
      tone: 'error',
      status: 'Pausado',
    }
  }
  if (failures.count > 0) {
    const plural = failures.count === 1 ? 'email automático no se pudo enviar' : 'emails automáticos no se pudieron enviar'
    return {
      ...base,
      description: `${formatCount(failures.count)} ${plural} en los últimos ${failures.days} días. Último fallo: ${formatDateTime(failures.last_failure_at)}.`,
      tone: 'error',
      status: failures.count === 1 ? '1 fallido' : `${formatCount(failures.count)} fallidos`,
    }
  }
  const waiting = waitingForQuota(queue)
  if (waiting > 0) {
    return {
      ...base,
      description: `${formatCount(waiting)} ${waiting === 1 ? 'email espera' : 'emails esperan'} a que se libere el cupo de las últimas 24 horas. Salen solos, no hace falta hacer nada.`,
      tone: 'neutral',
      status: 'Esperando cupo',
    }
  }
  return { ...base, description: `Sin fallos en los últimos ${failures.days} días.`, tone: 'success', status: 'Sin errores' }
}

function backupRow(backup) {
  const base = { key: 'backup', title: 'Backup de los datos', to: '/configuracion?tab=backup' }
  if (!backup.configured) {
    return { ...base, description: 'Todavía no se configuró la carpeta donde guardar el backup.', tone: 'warning', status: 'Sin configurar' }
  }
  if (backup.in_progress) {
    return { ...base, description: 'Hay un backup en curso.', tone: 'neutral', status: 'En curso' }
  }
  const failure = backup.last_failure
  if (failure) {
    return {
      ...base,
      description: `El último backup falló (${formatDateTime(failure.finished_at)}): ${(failure.error || 'error desconocido').replace(/\.$/, '')}.`,
      tone: 'error',
      status: 'Con errores',
    }
  }
  if (!backup.last_success) {
    return { ...base, description: 'Todavía no se hizo ningún backup.', tone: 'warning', status: 'Sin backups' }
  }
  const last = `Último backup: ${formatDateTime(backup.last_success.finished_at)} · ${formatFileSize(backup.last_success.size)}.`
  if (backup.stale) {
    return {
      ...base,
      description: `${last} Pasaron más de ${backup.stale_hours} h sin un backup nuevo.`,
      tone: 'warning',
      status: 'Desactualizado',
    }
  }
  return { ...base, description: last, tone: 'success', status: 'Correcto' }
}

function buildRows(alerts, year) {
  return [
    categoriesRow(alerts.categories_updated, year),
    recategorizationRow(alerts.recategorization, year),
    generationRow(alerts.last_generation),
    mailRow(alerts.mail_failures, alerts.mail_queue),
    backupRow(alerts.backup),
  ].filter(Boolean)
}

function AlertRow({ row, canOpen }) {
  const tone = TONES[row.tone]
  const content = (
    <>
      <span className={`material-symbols-outlined text-[20px] shrink-0 ${tone.iconClass}`} aria-hidden="true">{tone.icon}</span>
      <div className="flex flex-col min-w-0 flex-1">
        <span className="font-medium text-base text-on-surface">{row.title}</span>
        <span className="text-base text-on-surface-variant">{row.description}</span>
      </div>
      <span className={`${BADGE_CLASS} ${tone.badge}`}>{row.status}</span>
      {canOpen && <span className="material-symbols-outlined text-[20px] shrink-0 text-on-surface-variant" aria-hidden="true">chevron_right</span>}
    </>
  )
  const rowClass = 'flex items-center gap-3 py-3 px-4 sm:px-5'
  if (!canOpen) return <li className={rowClass}>{content}</li>
  return (
    <li>
      <Link
        to={row.to}
        className={`${rowClass} transition-colors hover:bg-surface-container-low focus-visible:outline-none focus-visible:bg-surface-container-low`}
      >
        {content}
      </Link>
    </li>
  )
}

function AlertCenterSkeleton() {
  return (
    <SkeletonStatus label="Cargando alertas..." className={PANEL_CLASS}>
      <HeadingSkeleton withAction />
      <div className="flex flex-col divide-y divide-outline-variant/20">
        {Array.from({ length: 4 }, (_, index) => (
          <div key={index} className="flex items-center gap-3 py-3 px-4 sm:px-5">
            <SkeletonBlock round className="w-5 h-5 shrink-0" />
            <div className="flex flex-col gap-1.5 flex-1">
              <SkeletonBlock className="h-4 w-2/5" />
              <SkeletonBlock soft className="h-3 w-3/5" />
            </div>
            <SkeletonBlock round className="h-6 w-24 shrink-0" />
          </div>
        ))}
      </div>
    </SkeletonStatus>
  )
}

export default function AlertCenterSection({ isLoading, alerts }) {
  if (isLoading) return <AlertCenterSkeleton />

  const rows = alerts ? buildRows(alerts, new Date().getFullYear()) : []
  const pending = rows.filter((row) => NEEDS_ACTION.has(row.tone)).length
  const summary = pending === 0 ? 'Todo en orden' : pending === 1 ? '1 por resolver' : `${pending} por resolver`

  return (
    <section className={PANEL_CLASS} aria-labelledby="alert-center-title">
      <SectionHeading
        id="alert-center-title"
        icon="notifications_active"
        title="Alertas y tareas pendientes"
        className={HEADING_CLASS}
        actions={alerts && (
          <span className={`${BADGE_CLASS} ${summaryTone(rows).badge}`}>
            {summary}
          </span>
        )}
      />
      {alerts ? (
        <ul className="flex flex-col divide-y divide-outline-variant/20">
          {rows.map((row) => (
            <AlertRow
              key={row.key}
              row={row}
              canOpen={Boolean(row.to)}
            />
          ))}
        </ul>
      ) : (
        <p className="px-4 sm:px-5 py-4 text-base text-on-surface-variant">Sin datos de alertas.</p>
      )}
    </section>
  )
}
