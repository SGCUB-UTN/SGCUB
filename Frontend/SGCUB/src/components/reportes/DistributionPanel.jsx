import { useState } from 'react'
import useEntered from '../../hooks/useEntered'
import { formatCount, formatPercentage } from '../cuota/cuotaPeriod'
import { shareOf } from '../finanzas/cashFormat'
import FilterSelect from '../shared/FilterSelect'
import SectionHeading from '../shared/SectionHeading'
import { ROW_HOVER, WIDTH_MOTION, grown } from '../shared/chartMotion'
import { FILTER_CLASS } from '../shared/listFilters'
import { PANEL_BODY_CLASS, PANEL_CLASS, PANEL_HEADING_CLASS } from '../shared/panel'
import { TEXT_BUTTON_CLASS } from '../shared/textButton'
import { DIMENSIONS, dimensionOf } from './distributionDimensions'
import { NO_DATA_KEY, NO_DATA_LABEL, countOf } from './reportCharts'

const VISIBLE_LIMIT = 10

const isNoData = (item) => item.key === NO_DATA_KEY || item.label === NO_DATA_LABEL

const barClass = (item, colors) => {
  if (isNoData(item)) return 'bg-outline-variant'
  return colors?.[item.key]?.fill ?? 'bg-primary'
}

function DistributionRows({ items, total, colors, selected, onSelect }) {
  const entered = useEntered()
  const max = Math.max(0, ...items.map((item) => item.count))
  return (
    <ul className="flex flex-col gap-1">
      {items.map((item) => {
        const share = formatPercentage(shareOf(item.count, total))
        const key = String(item.key)
        const active = selected === key
        return (
          <li key={key}>
            <button
              type="button"
              onClick={() => onSelect(active ? null : key)}
              disabled={item.count === 0}
              aria-pressed={active}
              aria-label={`${item.label}: ${formatCount(item.count)} (${share}). ${active ? 'Mostrando en el listado' : 'Ver en el listado'}`}
              className={`w-full text-left grid grid-cols-[minmax(0,1fr)_auto_auto] sm:grid-cols-[minmax(0,16rem)_1fr_auto_auto] items-center gap-x-4 gap-y-1 px-2 py-1.5 -mx-2 rounded-md cursor-pointer transition-colors disabled:cursor-default disabled:opacity-60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/60 ${active ? 'bg-primary/10 ring-1 ring-primary/40' : ROW_HOVER}`}
            >
            <span className={`text-base truncate ${isNoData(item) ? 'italic text-on-surface-variant' : 'text-on-surface'} ${active ? 'font-semibold' : ''}`} title={item.label}>
              {item.label}
            </span>
            <div className="hidden sm:block h-2.5 rounded bg-surface-container-high" aria-hidden="true">
              <div
                className={`h-full rounded ${barClass(item, colors)} ${WIDTH_MOTION}`}
                style={{ width: grown(entered, `${shareOf(item.count, max)}%`) }}
              />
            </div>
            <span className="text-base font-semibold tabular-nums text-on-surface text-right" aria-hidden="true">{formatCount(item.count)}</span>
            <span className="w-20 text-base tabular-nums text-on-surface-variant text-right" aria-hidden="true">{share}</span>
            </button>
          </li>
        )
      })}
    </ul>
  )
}

export default function DistributionPanel({ charts, total, players, value, onChange, selected, onSelect }) {
  const [expanded, setExpanded] = useState(false)
  const dimension = dimensionOf(value)
  const allItems = charts[dimension.value] ?? []
  const items = dimension.hideEmpty ? allItems.filter((item) => item.count > 0) : allItems
  const base = dimension.overTotal ? total : dimension.overPlayers ? players : countOf(items)
  const selectedIndex = items.findIndex((item) => String(item.key) === selected)
  const visible = expanded || selectedIndex >= VISIBLE_LIMIT ? items : items.slice(0, VISIBLE_LIMIT)
  const hidden = items.length - visible.length

  const change = (next) => {
    setExpanded(false)
    onChange(next)
  }

  return (
    <section className={PANEL_CLASS} aria-labelledby="padron-distribution-title">
      <SectionHeading
        id="padron-distribution-title"
        icon="bar_chart"
        title="Distribución"
        className={PANEL_HEADING_CLASS}
        actions={(
          <FilterSelect etiqueta="Ver por:" className={FILTER_CLASS} value={dimension.value} onChange={(event) => change(event.target.value)}>
            {DIMENSIONS.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
          </FilterSelect>
        )}
      />
      <div className={`${PANEL_BODY_CLASS} flex flex-col gap-3`}>
        <p className="text-sm text-on-surface-variant">
          Cantidad y porcentaje de las personas del resultado según {dimension.label.toLowerCase()}. {dimension.caption} Tocá un grupo para ver quiénes son en el listado.
        </p>
        {base === 0 ? (
          <p className="py-4 text-base text-on-surface-variant">{dimension.empty ?? 'Sin datos para mostrar.'}</p>
        ) : (
          <>
            <DistributionRows items={visible} total={base} colors={dimension.colors} selected={selected} onSelect={onSelect} />
            {(hidden > 0 || expanded) && (
              <button type="button" onClick={() => setExpanded((current) => !current)} className={`${TEXT_BUTTON_CLASS} self-start h-10 text-base`}>
                {expanded ? 'Ver menos' : `Ver todas (${formatCount(items.length)})`}
                <span className="material-symbols-outlined text-[20px]" aria-hidden="true">{expanded ? 'expand_less' : 'expand_more'}</span>
              </button>
            )}
          </>
        )}
      </div>
    </section>
  )
}
