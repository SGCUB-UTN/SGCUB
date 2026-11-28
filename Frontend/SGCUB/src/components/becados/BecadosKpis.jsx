import useEntered from '../../hooks/useEntered'
import { formatCount, formatMoney, formatPercentage, formatWholeMoney } from '../cuota/cuotaPeriod'
import { KpiColumn, KpiGrid } from '../shared/Kpi'
import { ROW_HOVER, WIDTH_MOTION, grown } from '../shared/chartMotion'

const MONTH_NAMES = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre']

const monthName = (month) => MONTH_NAMES[Number(month.split('-')[1]) - 1]

function MoneyValue({ amount }) {
  return <span title={formatMoney(amount)}>{formatWholeMoney(amount)}</span>
}

function CategoryBreakdown({ categories }) {
  const entered = useEntered()
  const max = Math.max(0, ...categories.map((category) => category.becados))
  return (
    <div className="pt-5 border-t border-outline-variant/30">
      <h3 className="text-base font-semibold text-on-surface">Becados por categoría</h3>
      <p className="text-sm text-on-surface-variant">Cantidad de personas del listado y monto bonificado en el mes.</p>
      <ul className="mt-3 flex flex-col gap-1">
        {categories.map((category) => (
          <li
            key={category.nombre}
            className={`grid grid-cols-[minmax(0,1fr)_auto] sm:grid-cols-[minmax(0,14rem)_1fr_auto_auto] items-center gap-x-4 gap-y-1 py-1 ${ROW_HOVER}`}
            aria-label={`${category.nombre}: ${formatCount(category.becados)} becados, ${formatMoney(category.monto)} bonificados`}
          >
            <span className="text-base text-on-surface truncate" title={category.nombre}>{category.nombre}</span>
            <div className="hidden sm:block h-2 rounded bg-surface-container-high" aria-hidden="true">
              <div
                className={`h-full rounded bg-primary ${WIDTH_MOTION}`}
                style={{ width: grown(entered, `${max ? (category.becados / max) * 100 : 0}%`) }}
              />
            </div>
            <span className="text-base font-semibold tabular-nums text-on-surface text-right whitespace-nowrap" aria-hidden="true">
              {formatCount(category.becados)} {category.becados === 1 ? 'becado' : 'becados'}
            </span>
            <span className="col-span-2 sm:col-span-1 text-base tabular-nums text-on-surface-variant sm:text-right sm:w-32 whitespace-nowrap" aria-hidden="true">
              <MoneyValue amount={category.monto} />
            </span>
          </li>
        ))}
      </ul>
    </div>
  )
}

export default function BecadosKpis({ reporte }) {
  const year = reporte.mes.slice(0, 4)
  const month = monthName(reporte.mes)
  const showBreakdown = reporte.categorias.length > 1
  return (
    <div className="flex flex-col gap-5">
      <KpiGrid columns={4}>
        <KpiColumn
          label="Becados vigentes"
          value={formatCount(reporte.becados_vigentes)}
          caption={`De ${formatCount(reporte.padron)} socios activos`}
        />
        <KpiColumn
          label="Parte del padrón"
          value={formatPercentage(reporte.porcentaje_padron)}
          caption="Socios activos con beca vigente"
        />
        <KpiColumn
          label={`Bonificado en ${month}`}
          value={<MoneyValue amount={reporte.bonificado_mes} />}
          caption="Descontado en las cuotas del mes"
        />
        <KpiColumn
          label={`Bonificado en ${year}`}
          value={<MoneyValue amount={reporte.bonificado_anio} />}
          caption={`Cuotas de enero a diciembre de ${year}`}
        />
      </KpiGrid>
      {showBreakdown && <CategoryBreakdown categories={reporte.categorias} />}
    </div>
  )
}
