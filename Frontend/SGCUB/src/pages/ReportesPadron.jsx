import { useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { downloadReportePadron } from '../api/reportesPadron'
import DistributionPanel from '../components/reportes/DistributionPanel'
import { DEFAULT_DIMENSION, dimensionOf } from '../components/reportes/distributionDimensions'
import MembershipEvolutionChart from '../components/reportes/MembershipEvolutionChart'
import ReportKpis from '../components/reportes/ReportKpis'
import PadronReportFilters from '../components/reportes/PadronReportFilters'
import PadronReportTable from '../components/reportes/PadronReportTable'
import { INITIAL_FILTERS, filtersFromParams, paramsFromFilters, sameFilters } from '../components/reportes/reportFilters'
import AppliedFilterChips from '../components/reportes/AppliedFilterChips'
import useFilterOptions from '../components/reportes/useFilterOptions'
import { EmptyState } from '../components/personas/tabs/parts'
import LoadErrorBanner from '../components/shared/LoadErrorBanner'
import PageHeader from '../components/shared/PageHeader'
import ReportExportMenu from '../components/shared/ReportExportMenu'
import SectionHeading from '../components/shared/SectionHeading'
import { SkeletonBlock, SkeletonStatus } from '../components/shared/Skeleton'
import { PANEL_BODY_CLASS, PANEL_CLASS, PANEL_HEADING_CLASS } from '../components/shared/panel'
import useReportePadron from '../hooks/useReportePadron'

const VIEW_PARAM = 'ver'
const GROUP_PARAM = 'grupo'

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
  const filterOptions = useFilterOptions()
  const { report, error, isLoading, retry } = useReportePadron(applied)

  const draft = draftState.base === appliedKey ? draftState.value : applied
  const pendingChanges = !sameFilters(draft, applied)
  const canClear = !sameFilters(draft, INITIAL_FILTERS) || !sameFilters(applied, INITIAL_FILTERS)

  const changeDraft = (changes) => setDraftState({ base: appliedKey, value: { ...draft, ...changes } })

  const dimension = dimensionOf(searchParams.get(VIEW_PARAM))
  const view = dimension.value
  const group = searchParams.get(GROUP_PARAM)
  const withView = (params, nextView = view, nextGroup = null) => ({
    ...params,
    ...(nextView === DEFAULT_DIMENSION ? {} : { [VIEW_PARAM]: nextView }),
    ...(nextGroup ? { [GROUP_PARAM]: nextGroup } : {}),
  })

  const apply = () => setSearchParams(withView(paramsFromFilters(draft)), { replace: true })

  const clear = () => {
    setDraftState({ base: null, value: INITIAL_FILTERS })
    setSearchParams(withView({}), { replace: true })
  }

  const removeFilter = (reset) => {
    setDraftState({ base: null, value: INITIAL_FILTERS })
    setSearchParams(withView(paramsFromFilters({ ...applied, ...reset })), { replace: true })
  }

  const changeView = (nextView) => setSearchParams(withView(paramsFromFilters(applied), nextView), { replace: true })

  const selectGroup = (key) => setSearchParams(withView(paramsFromFilters(applied), view, key), { replace: true })

  const groupItem = group && report ? (report.charts[view] ?? []).find((item) => String(item.key) === group) : null
  const groupChanges = groupItem && dimension.promote ? dimension.promote(group, filterOptions) : null
  const people = useMemo(
    () => (report && groupItem ? report.people.filter((row) => dimension.match(row, group)) : report?.people ?? []),
    [report, groupItem, dimension, group],
  )

  const promoteGroup = () => {
    setDraftState({ base: null, value: INITIAL_FILTERS })
    setSearchParams(withView(paramsFromFilters({ ...applied, ...groupChanges })), { replace: true })
  }

  const selection = groupItem
    ? {
      text: `${dimension.label}: ${groupItem.label}`,
      count: people.length,
      onClear: () => selectGroup(null),
      onPromote: groupChanges ? promoteGroup : null,
    }
    : null

  return (
    <div className="w-full flex flex-col gap-5 pb-8">
      <PageHeader
        breadcrumb={[{ label: 'Reportes' }, { label: 'Padrón' }]}
        title="Reporte del padrón"
        actions={(
          <>
            {pendingChanges && <p className="text-base text-on-surface-variant">Aplicá los filtros para exportar.</p>}
            <ReportExportMenu
              onExport={(format) => downloadReportePadron(applied, format, view)}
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
          actions={pendingChanges && <span className="text-base text-on-surface-variant">Hay cambios sin aplicar</span>}
        />
        <div className={`${PANEL_BODY_CLASS} flex flex-col gap-4`}>
          <AppliedFilterChips filters={applied} options={filterOptions} onRemove={removeFilter} />
          <PadronReportFilters
            key={appliedKey}
            filters={draft}
            options={filterOptions}
            onChange={changeDraft}
            onApply={apply}
            onClear={clear}
            canApply={pendingChanges}
            canClear={canClear}
          />
        </div>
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
              <ReportKpis kpis={report.kpis} filters={applied} />
              <DistributionPanel
                charts={report.charts}
                total={report.kpis.total}
                players={report.kpis.players}
                value={view}
                onChange={changeView}
                selected={groupItem ? group : null}
                onSelect={selectGroup}
              />
              <PadronReportTable key={`${appliedKey}-${group ?? ''}`} people={people} view={view} selection={selection} />
              <MembershipEvolutionChart evolution={report.evolution} />
            </div>
          )}
        </div>
      )}
    </div>
  )
}

export default ReportesPadron
