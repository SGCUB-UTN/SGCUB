import useEntered from '../../hooks/useEntered'
import { formatCount, formatPercentage } from '../cuota/cuotaPeriod'
import { WIDTH_MOTION, grown } from '../shared/chartMotion'
import { KpiColumn, KpiGrid } from '../shared/Kpi'
import { PANEL_CLASS } from '../shared/panel'
import { NO_DATA_KEY, formatDecimal } from './reportCharts'

const BASE_NOUNS = { '': ['personas', 'activas', 'inactivas'], socios: ['socios', 'activos', 'inactivos'], jugadores: ['jugadores', 'activos', 'inactivos'], docentes: ['docentes', 'activos', 'inactivos'] }

const baseLabel = ({ entity, status }) => {
  const [noun, active, inactive] = BASE_NOUNS[entity] ?? BASE_NOUNS['']
  if (status === 'activos') return `${noun} ${active}`
  if (status === 'inactivos') return `${noun} ${inactive}`
  return noun
}

function TotalKpi({ kpis, filters }) {
  const entered = useEntered()
  const share = kpis.base_share ?? 0
  return (
    <div className="min-w-0 h-full flex flex-col">
      <h3 className="text-sm font-semibold uppercase tracking-wider text-on-surface-variant">Personas en el resultado</h3>
      <p className="mt-1 text-2xl font-bold tabular-nums leading-tight text-on-surface">
        {formatCount(kpis.total)}
        <span className="ml-2 text-base font-semibold text-primary">{formatPercentage(share)}</span>
      </p>
      <div role="meter" aria-valuemin={0} aria-valuemax={100} aria-valuenow={share} aria-label="Porcentaje del total" className="pt-2">
        <div className="h-2 rounded bg-primary-fixed overflow-hidden">
          <div className={`h-full rounded bg-primary ${WIDTH_MOTION}`} style={{ width: grown(entered, `${Math.min(share, 100)}%`) }} />
        </div>
      </div>
      <p className="mt-auto pt-1 text-sm text-on-surface-variant">De {formatCount(kpis.base_total)} {baseLabel(filters)}</p>
    </div>
  )
}

function FeesKpi({ kpis }) {
  const entered = useEntered()
  const share = kpis.fees_up_to_date_share
  return (
    <div className="min-w-0 h-full flex flex-col">
      <h3 className="text-sm font-semibold uppercase tracking-wider text-on-surface-variant">Al día con la cuota</h3>
      <p className="mt-1 text-2xl font-bold tabular-nums leading-tight text-on-surface">{share == null ? '—' : formatPercentage(share)}</p>
      <div role="meter" aria-valuemin={0} aria-valuemax={100} aria-valuenow={share ?? 0} aria-label="Socios al día con la cuota" className="pt-2">
        <div className="h-2 rounded bg-error/25 overflow-hidden">
          <div className={`h-full rounded bg-emerald-600 ${WIDTH_MOTION}`} style={{ width: grown(entered, `${Math.min(share ?? 0, 100)}%`) }} />
        </div>
      </div>
      <p className="mt-auto pt-1 text-sm text-on-surface-variant">
        {kpis.members
          ? `${formatCount(kpis.fees_with_debt)} con cuotas vencidas, de ${formatCount(kpis.members)} ${kpis.members === 1 ? 'socio' : 'socios'}`
          : 'No hay socios en el resultado'}
      </p>
    </div>
  )
}

function MovementKpi({ kpis }) {
  return (
    <div className="min-w-0 h-full flex flex-col">
      <h3 className="text-sm font-semibold uppercase tracking-wider text-on-surface-variant">Altas y bajas {kpis.year}</h3>
      <p className="mt-1 flex items-baseline gap-4 text-2xl font-bold tabular-nums leading-tight text-on-surface">
        <span className="inline-flex items-center gap-1">
          <span className="material-symbols-outlined text-emerald-600" style={{ fontSize: 22 }} aria-hidden="true">arrow_upward</span>
          {formatCount(kpis.joins_year)}
        </span>
        <span className="inline-flex items-center gap-1">
          <span className="material-symbols-outlined text-error" style={{ fontSize: 22 }} aria-hidden="true">arrow_downward</span>
          {formatCount(kpis.leaves_year)}
        </span>
      </p>
      <p className="mt-auto pt-1 text-sm text-on-surface-variant">
        {formatCount(kpis.joins_year)} {kpis.joins_year === 1 ? 'alta' : 'altas'} y {formatCount(kpis.leaves_year)} {kpis.leaves_year === 1 ? 'baja' : 'bajas'} en el año
      </p>
    </div>
  )
}

export default function ReportKpis({ kpis, ageRanges, filters }) {
  const withoutBirthDate = ageRanges.find((item) => item.key === NO_DATA_KEY)?.count ?? 0
  return (
    <section className={`${PANEL_CLASS} p-4 sm:p-5`} aria-label="Resumen del reporte">
      <KpiGrid columns={4}>
        <TotalKpi kpis={kpis} filters={filters} />
        <KpiColumn
          label="Edad promedio"
          value={kpis.average_age == null ? '—' : `${formatDecimal(kpis.average_age)} años`}
          caption={withoutBirthDate ? `${formatCount(withoutBirthDate)} sin fecha de nacimiento` : 'Sobre todas las personas'}
        />
        <FeesKpi kpis={kpis} />
        <MovementKpi kpis={kpis} />
      </KpiGrid>
    </section>
  )
}
