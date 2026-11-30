import { useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { downloadReportePadron } from '../api/reportesPadron'
import DistributionPanel from '../components/reportes/DistributionPanel'
import { DEFAULT_DIMENSION, dimensionOf } from '../components/reportes/distributionDimensions'
import MembershipEvolutionChart from '../components/reportes/MembershipEvolutionChart'
import ReportKpis from '../components/reportes/ReportKpis'
import PadronReportFilters from '../components/reportes/PadronReportFilters'
import PadronReportTable from '../components/reportes/PadronReportTable'
import { INITIAL_FILTERS, activeFilterCount, filtersFromParams, paramsFromFilters, sameFilters } from '../components/reportes/reportFilters'
import { EmptyState } from '../components/personas/tabs/parts'
import LoadErrorBanner from '../components/shared/LoadErrorBanner'
import PageHeader from '../components/shared/PageHeader'
import ReportExportMenu from '../components/shared/ReportExportMenu'
import SectionHeading from '../components/shared/SectionHeading'
import { SkeletonBlock, SkeletonStatus } from '../components/shared/Skeleton'
import { PANEL_BODY_CLASS, PANEL_CLASS, PANEL_HEADING_CLASS } from '../components/shared/panel'
import { TEXT_BUTTON_CLASS } from '../components/shared/textButton'
import useReportePadron from '../hooks/useReportePadron'

function FilterCountBadge({ count }) {
  if (!count) return null
  return (
    <span className="inline-flex items-center px-2 py-0.5 rounded-full bg-primary/10 text-primary text-xs font-semibold tabular-nums">
      {count} {count === 1 ? 'filtro activo' : 'filtros activos'}
    </span>
  )
}

const VIEW_PARAM = 'ver'

function ReportSkeleton() {
  return (
    <SkeletonStatus label="Generando reporte..." className="flex flex-col gap-4">
      <SkeletonBlock className="h-28 w-full" soft />
      <div className="grid gap-4 lg:grid-cols-3">
        {[0, 1, 2].map((index) => <SkeletonBlock key={index} className="h-52" soft />)}
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        {[0, 1].map((index) => <SkeletonBlock key={index} className="h-52" soft />)}
      </div>
    </SkeletonStatus>
  )
}

function ReportesPadron() {
  const [searchParams, setSearchParams] = useSearchParams()
  const applied = useMemo(() => filtersFromParams(searchParams), [searchParams])
  const appliedKey = JSON.stringify(applied)
  const [draftState, setDraftState] = useState({ base: null, value: INITIAL_FILTERS })
  const [filtersOpen, setFiltersOpen] = useState(true)
  const { report, error, isLoading, retry } = useReportePadron(applied)

  const draft = draftState.base === appliedKey ? draftState.value : applied
  const pendingChanges = !sameFilters(draft, applied)
  const canClear = !sameFilters(draft, INITIAL_FILTERS) || !sameFilters(applied, INITIAL_FILTERS)

  const changeDraft = (changes) => setDraftState({ base: appliedKey, value: { ...draft, ...changes } })

  const view = dimensionOf(searchParams.get(VIEW_PARAM)).value
  const withView = (params, nextView = view) => (nextView === DEFAULT_DIMENSION ? params : { ...params, [VIEW_PARAM]: nextView })

  const apply = () => setSearchParams(withView(paramsFromFilters(draft)), { replace: true })

  const clear = () => {
    setDraftState({ base: null, value: INITIAL_FILTERS })
    setSearchParams(withView({}), { replace: true })
  }

  const changeView = (nextView) => setSearchParams(withView(paramsFromFilters(applied), nextView), { replace: true })

  return (
    <div className="w-full flex flex-col gap-5 pb-8">
      <PageHeader
        breadcrumb={[{ label: 'Personas' }, { label: 'Reportes' }]}
        title="Reportes del padrón"
        actions={(
          <>
            {pendingChanges && <p className="text-base text-on-surface-variant">Aplicá los filtros para exportar.</p>}
            <ReportExportMenu
              onExport={(format) => downloadReportePadron(applied, format)}
              disabled={isLoading || !report || pendingChanges}
            />
          </>
        )}
      />

      <section className={PANEL_CLASS} aria-labelledby="padron-report-filters-title">
        <SectionHeading
          id="padron-report-filters-title"
          icon="filter_alt"
          title="Filtros"
          className={PANEL_HEADING_CLASS}
          actions={(
            <>
              {pendingChanges && <span className="text-sm text-on-surface-variant">Hay cambios sin aplicar</span>}
              <FilterCountBadge count={activeFilterCount(applied)} />
              <button
                type="button"
                onClick={() => setFiltersOpen((current) => !current)}
                aria-expanded={filtersOpen}
                aria-controls="padron-report-filters"
                className={`${TEXT_BUTTON_CLASS} text-sm`}
              >
                {filtersOpen ? 'Ocultar' : 'Mostrar'}
                <span className="material-symbols-outlined" style={{ fontSize: 18 }} aria-hidden="true">
                  {filtersOpen ? 'expand_less' : 'expand_more'}
                </span>
              </button>
            </>
          )}
        />
        {filtersOpen && (
          <div id="padron-report-filters" className={PANEL_BODY_CLASS}>
            <PadronReportFilters
              filters={draft}
              onChange={changeDraft}
              onApply={apply}
              onClear={clear}
              canApply={pendingChanges}
              canClear={canClear}
            />
          </div>
        )}
      </section>

      {error ? (
        <LoadErrorBanner message={error} onRetry={retry} />
      ) : !report ? (
        <ReportSkeleton />
      ) : (
        <div aria-busy={isLoading} className={`transition-opacity duration-150 ${isLoading ? 'opacity-60 pointer-events-none' : ''}`}>
          {report.kpis.total === 0 ? (
            <EmptyState icon="person_search" title="Sin resultados" description="No hay personas que cumplan con los filtros aplicados." />
          ) : (
            <div className="flex flex-col gap-4">
              <ReportKpis kpis={report.kpis} ageRanges={report.charts.age_ranges} filters={applied} />
              <DistributionPanel charts={report.charts} total={report.kpis.total} value={view} onChange={changeView} />
              <PadronReportTable key={appliedKey} people={report.people} />
              <MembershipEvolutionChart evolution={report.evolution} />
            </div>
          )}
        </div>
      )}
    </div>
  )
}

export default ReportesPadron
