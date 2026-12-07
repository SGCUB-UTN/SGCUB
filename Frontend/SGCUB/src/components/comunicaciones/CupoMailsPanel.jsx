import { PANEL_BODY_CLASS, PANEL_CLASS } from '../shared/panel'
import SectionHeading from '../shared/SectionHeading'

const PRIORITY_LABELS = [
  { key: 'critica', label: 'Comprobantes' },
  { key: 'alta', label: 'Avisos y comunicados' },
  { key: 'masiva', label: 'Emisión de cuotas' },
]

const formatDateTime = (iso) =>
  new Date(iso).toLocaleString('es-AR', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' })

function Stat({ label, value, detail }) {
  return (
    <div className="flex flex-col gap-0.5">
      <span className="text-xs text-on-surface-variant">{label}</span>
      <span className="text-lg font-semibold text-on-surface tabular-nums">{value}</span>
      {detail && <span className="text-xs text-on-surface-variant">{detail}</span>}
    </div>
  )
}

export default function CupoMailsPanel({ cupo }) {
  if (!cupo) return null
  const limit = Number(cupo.limite_total ?? 0)
  const sent = Number(cupo.enviados_24h ?? 0)
  const reserve = Number(cupo.reserva_critica ?? 0)
  const pending = Number(cupo.pendientes_en_cola ?? 0)
  const byPriority = cupo.pendientes_por_prioridad ?? {}
  const usage = limit > 0 ? Math.min(100, Math.round((sent / limit) * 100)) : 0
  const reserveStart = limit > 0 ? Math.round(((limit - reserve) / limit) * 100) : 100

  return (
    <section className={PANEL_CLASS} aria-labelledby="cupo-mails-heading">
      <SectionHeading id="cupo-mails-heading" icon="outgoing_mail" title="Envío de mails en las últimas 24 horas" />
      <div className={`${PANEL_BODY_CLASS} flex flex-col gap-4`}>
        {cupo.pausado_hasta && (
          <div role="alert" className="rounded-md border border-error/30 bg-error-container/40 px-3 py-2 text-sm text-on-error-container">
            El envío está pausado hasta las {formatDateTime(cupo.pausado_hasta)}. {cupo.motivo_pausa}
          </div>
        )}
        <div className="flex flex-col gap-1.5">
          <div className="flex items-baseline justify-between gap-2 text-sm">
            <span className="text-on-surface">
              <span className="font-semibold tabular-nums">{sent}</span> de {limit} mails enviados
            </span>
            <span className="text-xs text-on-surface-variant">Los últimos {reserve} quedan reservados para comprobantes</span>
          </div>
          <div
            className="relative h-2.5 w-full overflow-hidden rounded-full bg-surface-container-high"
            role="progressbar"
            aria-valuemin={0}
            aria-valuemax={limit}
            aria-valuenow={sent}
            aria-label="Mails enviados en las últimas 24 horas"
          >
            <div className="absolute inset-y-0 right-0 bg-warning/30" style={{ left: `${reserveStart}%` }} aria-hidden="true" />
            <div className="absolute inset-y-0 left-0 bg-primary" style={{ width: `${usage}%` }} />
          </div>
        </div>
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
    </section>
  )
}
