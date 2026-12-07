import { waitingForQuota } from './mailOutlook'

const PRIORITY_LABELS = [
  { key: 'critica', label: 'Comprobantes' },
  { key: 'alta', label: 'Avisos y comunicados' },
  { key: 'masiva', label: 'Emisión de cuotas' },
]

function Stat({ label, value, detail }) {
  return (
    <div className="flex flex-col gap-0.5">
      <span className="text-sm text-on-surface-variant">{label}</span>
      <span className="text-lg font-semibold text-on-surface tabular-nums">{value}</span>
      {detail && <span className="text-sm text-on-surface-variant">{detail}</span>}
    </div>
  )
}

export default function MailQuota({ cupo }) {
  const limit = Number(cupo.limite_total ?? 0)
  const sent = Number(cupo.enviados_24h ?? 0)
  const reserve = Number(cupo.reserva_critica ?? 0)
  const pending = Number(cupo.pendientes_en_cola ?? 0)
  const byPriority = cupo.pendientes_por_prioridad ?? {}
  const usage = limit > 0 ? Math.min(100, Math.round((sent / limit) * 100)) : 0
  const waiting = waitingForQuota(cupo)
  const reserveStart = limit > 0 ? Math.round(((limit - reserve) / limit) * 100) : 100

  return (
    <div className="flex flex-col gap-4" aria-labelledby="mail-quota-title" role="group">
      <h3 id="mail-quota-title" className="text-sm font-semibold uppercase tracking-wider text-on-surface-variant">
        Cupo de las últimas 24 horas
      </h3>
      <div className="flex flex-col gap-1.5">
        <div className="flex flex-wrap items-baseline justify-between gap-2 text-base">
          <span className="text-on-surface">
            <span className="font-semibold tabular-nums">{sent}</span> de {limit} emails enviados
          </span>
          <span className="text-sm text-on-surface-variant">Los últimos {reserve} quedan reservados para recibos</span>
        </div>
        <div
          className="relative h-2.5 w-full overflow-hidden rounded-full bg-surface-container-high"
          role="progressbar"
          aria-valuemin={0}
          aria-valuemax={limit}
          aria-valuenow={sent}
          aria-label="Emails enviados en las últimas 24 horas"
        >
          <div className="absolute inset-y-0 right-0 bg-amber-200" style={{ left: `${reserveStart}%` }} aria-hidden="true" />
          <div className="absolute inset-y-0 left-0 bg-primary" style={{ width: `${usage}%` }} />
        </div>
      </div>
      {waiting > 0 && !cupo.pausado_hasta && (
        <p className="flex items-start gap-2 text-base text-on-surface-variant">
          <span className="material-symbols-outlined shrink-0 text-amber-700" style={{ fontSize: 20 }} aria-hidden="true">hourglass_top</span>
          {waiting === 1 ? '1 email espera' : `${waiting} emails esperan`} a que se libere el cupo: salen solos a medida que pasan 24 horas de los envíos anteriores.
        </p>
      )}
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-3">
        <Stat label="Disponibles para avisos" value={cupo.cupo_general_disponible ?? 0} />
        <Stat label="Disponibles para comprobantes" value={cupo.cupo_critico_disponible ?? 0} />
        <Stat
          label="Pendientes en cola"
          value={pending}
          detail={pending > 0 ? PRIORITY_LABELS.filter(({ key }) => byPriority[key]).map(({ key, label }) => `${label}: ${byPriority[key]}`).join(' · ') : null}
        />
      </div>
    </div>
  )
}
