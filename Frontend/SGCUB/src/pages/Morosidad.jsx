import { useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { downloadReporteMorosidad, getReporteMorosidad } from '../api/morosidad'
import MorosidadFilters from '../components/finanzas/MorosidadFilters'
import MorosidadReport from '../components/finanzas/MorosidadReport'
import { defaultReference, filtersFromParams, paramsFromFilters } from '../components/finanzas/delinquencyFilters'
import PageHeader from '../components/shared/PageHeader'
import SectionHeading from '../components/shared/SectionHeading'
import ReportExportMenu from '../components/shared/ReportExportMenu'
import { PANEL_BODY_CLASS, PANEL_CLASS, PANEL_HEADING_CLASS } from '../components/shared/panel'
import useCategorias from '../hooks/useCategorias'

function Morosidad() {
  const { categorias } = useCategorias()
  const [searchParams, setSearchParams] = useSearchParams()
  const filters = useMemo(() => filtersFromParams(searchParams), [searchParams])
  const requestKey = JSON.stringify(filters)
  const [result, setResult] = useState({ key: null, reporte: null, error: '' })
  const [attempt, setAttempt] = useState(0)
  const isLoading = result.key !== requestKey

  useEffect(() => {
    let active = true
    getReporteMorosidad(JSON.parse(requestKey))
      .then((reporte) => active && setResult({ key: requestKey, reporte, error: '' }))
      .catch((requestError) => active && setResult({
        key: requestKey,
        reporte: null,
        error: requestError.response?.data?.detail || 'No se pudo generar el reporte de morosidad.',
      }))
    return () => { active = false }
  }, [requestKey, attempt])

  const changeFilters = (changes) => {
    const next = { ...filters, ...changes }
    if (changes.periodo && changes.periodo !== filters.periodo) next.referencia = defaultReference(changes.periodo)
    setSearchParams(paramsFromFilters(next), { replace: true })
  }

  const refresh = () => setAttempt((current) => current + 1)

  const retry = () => {
    setResult((current) => ({ ...current, key: null }))
    setAttempt((current) => current + 1)
  }

  return (
    <div className="w-full flex flex-col gap-5 pb-8">
      <PageHeader
        breadcrumb={[{ label: 'Reportes' }, { label: 'Morosidad' }]}
        title="Reporte de morosidad"
        actions={(
          <ReportExportMenu
            onExport={(format) => downloadReporteMorosidad(filters, format)}
            disabled={isLoading || !result.reporte}
          />
        )}
      />

      <section className={PANEL_CLASS} aria-labelledby="morosidad-filters-title">
        <SectionHeading id="morosidad-filters-title" icon="filter_alt" title="Filtros" className={PANEL_HEADING_CLASS} />
        <div className={PANEL_BODY_CLASS}>
          <MorosidadFilters
            filters={filters}
            onChange={changeFilters}
            categorias={categorias}
          />
        </div>
      </section>

      <MorosidadReport reporte={result.reporte} isLoading={isLoading} error={isLoading ? '' : result.error} onRetry={retry} onPaid={refresh} />
    </div>
  )
}

export default Morosidad
