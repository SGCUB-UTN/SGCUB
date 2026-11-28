import { useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { downloadReporteBecados, getReporteBecados } from '../api/becados'
import BecadosFilters from '../components/becados/BecadosFilters'
import BecadosKpis from '../components/becados/BecadosKpis'
import BecadosTable from '../components/becados/BecadosTable'
import { filtersFromParams, hasCustomFilters, paramsFromFilters } from '../components/becados/becadosReport'
import LoadErrorBanner from '../components/shared/LoadErrorBanner'
import PageHeader from '../components/shared/PageHeader'
import ReportExportMenu from '../components/shared/ReportExportMenu'
import SectionHeading from '../components/shared/SectionHeading'
import { HeadingSkeleton, LineSkeletons, SkeletonStatus, TableSkeletonRows } from '../components/shared/Skeleton'
import { PANEL_BODY_CLASS, PANEL_CLASS, PANEL_HEADING_CLASS } from '../components/shared/panel'
import useCategorias from '../hooks/useCategorias'

function ReportSkeleton() {
  return (
    <SkeletonStatus label="Consultando becas..." className="flex flex-col gap-5">
      <div className={PANEL_CLASS}>
        <HeadingSkeleton withAction />
        <div className={`${PANEL_BODY_CLASS} grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-6`}>
          {[0, 1, 2, 3].map((index) => <LineSkeletons key={index} count={3} />)}
        </div>
      </div>
      <div className={PANEL_CLASS}>
        <HeadingSkeleton />
        <table className="w-full">
          <tbody>
            <TableSkeletonRows colSpan={5} animated={false} />
          </tbody>
        </table>
      </div>
    </SkeletonStatus>
  )
}

function Becados() {
  const { categorias } = useCategorias()
  const [searchParams, setSearchParams] = useSearchParams()
  const filters = useMemo(() => filtersFromParams(searchParams), [searchParams])
  const requestKey = JSON.stringify(filters)
  const [result, setResult] = useState({ key: null, reporte: null, error: '' })
  const [attempt, setAttempt] = useState(0)
  const isLoading = result.key !== requestKey

  useEffect(() => {
    let active = true
    const requested = JSON.parse(requestKey)
    getReporteBecados(requested)
      .then((reporte) => active && setResult({ key: requestKey, reporte, error: '' }))
      .catch((requestError) => active && setResult({
        key: requestKey,
        reporte: null,
        error: requestError.response?.data?.detail || 'No se pudo generar el reporte de becados.',
      }))
    return () => { active = false }
  }, [requestKey, attempt])

  const changeFilters = (changes) => {
    setSearchParams(paramsFromFilters({ ...filters, ...changes }), { replace: true })
  }

  const clearFilters = () => setSearchParams({}, { replace: true })

  const retry = () => {
    setResult((current) => ({ ...current, key: null }))
    setAttempt((current) => current + 1)
  }

  const { reporte, error } = result
  const canClear = hasCustomFilters(filters)
  const monthLabel = reporte?.mes_label.toLowerCase() ?? ''

  return (
    <div className="w-full flex flex-col gap-5 pb-8">
      <PageHeader
        breadcrumb={[{ label: 'Reportes' }, { label: 'Becados' }]}
        title="Reporte de becados"
        actions={(
          <ReportExportMenu
            onExport={(format) => downloadReporteBecados(filters, format)}
            disabled={isLoading || !reporte || reporte.filas.length === 0}
          />
        )}
      />

      <section className={PANEL_CLASS} aria-labelledby="becados-filters-title">
        <SectionHeading id="becados-filters-title" icon="filter_alt" title="Filtros" className={PANEL_HEADING_CLASS} />
        <div className={PANEL_BODY_CLASS}>
          <BecadosFilters
            filters={filters}
            onChange={changeFilters}
            onClear={clearFilters}
            canClear={canClear}
            categorias={categorias}
          />
        </div>
      </section>

      {error && !isLoading ? (
        <LoadErrorBanner message={error} onRetry={retry} />
      ) : !reporte ? (
        <ReportSkeleton />
      ) : (
        <div className={`flex flex-col gap-5 transition-opacity ${isLoading ? 'opacity-60 pointer-events-none' : ''}`} aria-busy={isLoading}>
          <section className={PANEL_CLASS} aria-labelledby="becados-kpis-title">
            <SectionHeading
              id="becados-kpis-title"
              icon="volunteer_activism"
              title="Resumen"
              className={PANEL_HEADING_CLASS}
              actions={(
                <p className="text-sm text-on-surface-variant">
                  {reporte.estado} · {reporte.alcance} · {reporte.mes_label} · Generado el {reporte.fecha}
                </p>
              )}
            />
            <div className={PANEL_BODY_CLASS}>
              <BecadosKpis reporte={reporte} />
            </div>
          </section>

          <section className={PANEL_CLASS} aria-labelledby="becados-list-title">
            <SectionHeading id="becados-list-title" icon="list_alt" title="Listado de becas" className={PANEL_HEADING_CLASS} />
            <BecadosTable
              key={requestKey}
              filas={reporte.filas}
              monthLabel={monthLabel}
              onClearFilters={clearFilters}
              canClear={canClear}
            />
          </section>

          <p className="text-sm text-on-surface-variant">
            Lo bonificado es lo que se descontó en las cuotas ya generadas. Una beca que empieza más adelante figura como programada y todavía no descuenta.
          </p>
        </div>
      )}
    </div>
  )
}

export default Becados
