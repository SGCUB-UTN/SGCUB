import { useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { downloadEventosAuditoria, getEventosAuditoria, getOpcionesAuditoria } from '../api/auditoria'
import AuditFilters from '../components/auditoria/AuditFilters'
import AuditTable from '../components/auditoria/AuditTable'
import { filtersFromParams, hasCustomFilters, paramsFromFilters, requestParams } from '../components/auditoria/filterParams'
import LoadErrorBanner from '../components/shared/LoadErrorBanner'
import PageHeader from '../components/shared/PageHeader'
import ReportExportMenu from '../components/shared/ReportExportMenu'
import SectionHeading from '../components/shared/SectionHeading'
import { HeadingSkeleton, SkeletonBlock, SkeletonStatus, TableSkeletonRows } from '../components/shared/Skeleton'
import TablePagination from '../components/shared/TablePagination'
import { formatCount } from '../components/cuota/cuotaPeriod'
import { PANEL_BODY_CLASS, PANEL_CLASS, PANEL_HEADING_CLASS } from '../components/shared/panel'

const errorMessage = (requestError, fallback) => {
  const data = requestError.response?.data
  if (data?.detail) return data.detail
  const firstField = data && Object.values(data)[0]
  return Array.isArray(firstField) ? firstField[0] : fallback
}

function FiltersSkeleton() {
  return (
    <SkeletonStatus label="Cargando los filtros...">
      <div className="flex flex-col gap-6">
        <SkeletonBlock className="h-10 w-full sm:max-w-xl" />
        <div className="grid gap-x-10 gap-y-6 md:grid-cols-2 lg:grid-cols-3">
          {[0, 1, 2].map((group) => (
            <div key={group} className="flex flex-col gap-3">
              <SkeletonBlock soft className="h-3.5 w-16" />
              <SkeletonBlock className="h-10 w-full" />
              <SkeletonBlock className="h-10 w-full" />
            </div>
          ))}
        </div>
      </div>
    </SkeletonStatus>
  )
}

function ListSkeleton() {
  return (
    <div className={PANEL_CLASS}>
      <HeadingSkeleton />
      <table className="w-full">
        <tbody>
          <TableSkeletonRows colSpan={6} label="Consultando la auditoría..." />
        </tbody>
      </table>
    </div>
  )
}

function useAuditOptions() {
  const [state, setState] = useState({ opciones: null, error: false })
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    let active = true
    getOpcionesAuditoria()
      .then((opciones) => active && setState({ opciones, error: false }))
      .catch(() => active && setState({ opciones: null, error: true }))
    return () => { active = false }
  }, [attempt])

  const retry = () => {
    setState({ opciones: null, error: false })
    setAttempt((current) => current + 1)
  }

  return { ...state, retry }
}

function Auditoria() {
  const [searchParams, setSearchParams] = useSearchParams()
  const filters = useMemo(() => filtersFromParams(searchParams), [searchParams])
  const requestKey = JSON.stringify(requestParams(filters))
  const [result, setResult] = useState({ key: null, data: null, error: '' })
  const [attempt, setAttempt] = useState(0)
  const options = useAuditOptions()
  const isLoading = result.key !== requestKey

  useEffect(() => {
    let active = true
    getEventosAuditoria(JSON.parse(requestKey))
      .then((data) => active && setResult({ key: requestKey, data, error: '' }))
      .catch((requestError) => active && setResult({
        key: requestKey,
        data: null,
        error: errorMessage(requestError, 'No se pudo consultar la auditoría.'),
      }))
    return () => { active = false }
  }, [requestKey, attempt])

  const changeFilters = (changes) => {
    const pagina = 'pagina' in changes ? changes.pagina : 1
    setSearchParams(paramsFromFilters({ ...filters, ...changes, pagina }), { replace: true })
  }

  const clearFilters = () => setSearchParams({}, { replace: true })

  const retry = () => {
    setResult((current) => ({ ...current, key: null }))
    setAttempt((current) => current + 1)
  }

  const { data, error } = result
  const canClear = hasCustomFilters(filters)
  const exportAs = (format) => {
    const params = JSON.parse(requestKey)
    delete params.page
    return downloadEventosAuditoria(params, format)
  }
  const socioName = filters.socio && data?.results.find((evento) => String(evento.socio?.id) === filters.socio)?.socio.nombre

  return (
    <div className="w-full flex flex-col gap-5 pb-8">
      <div>
        <PageHeader
          breadcrumb={[{ label: 'Auditoría' }]}
          title="Auditoría"
          actions={<ReportExportMenu onExport={exportAs} disabled={isLoading || !data?.count} />}
        />
        <p className="text-base text-on-surface-variant max-w-3xl">
          Todo lo que se registró en el sistema: quién lo hizo, quién lo autorizó y por qué.
        </p>
      </div>

      <section className={PANEL_CLASS} aria-labelledby="auditoria-filters-title">
        <SectionHeading id="auditoria-filters-title" icon="filter_alt" title="Filtros" className={PANEL_HEADING_CLASS} />
        <div className={PANEL_BODY_CLASS}>
          {options.error ? (
            <LoadErrorBanner message="No se pudieron cargar las opciones de los filtros." onRetry={options.retry} />
          ) : !options.opciones ? (
            <FiltersSkeleton />
          ) : (
            <AuditFilters
              filters={filters}
              opciones={options.opciones}
              socioName={socioName}
              onChange={changeFilters}
              onClear={clearFilters}
              canClear={canClear}
            />
          )}
        </div>
      </section>

      {error && !isLoading ? (
        <LoadErrorBanner message={error} onRetry={retry} />
      ) : !data ? (
        <ListSkeleton />
      ) : (
        <section
          className={`${PANEL_CLASS} transition-opacity ${isLoading ? 'opacity-60 pointer-events-none' : ''}`}
          aria-labelledby="auditoria-list-title"
          aria-busy={isLoading}
        >
          <SectionHeading
            id="auditoria-list-title"
            icon="history"
            title="Acciones registradas"
            className={PANEL_HEADING_CLASS}
            actions={(
              <p className="text-base text-on-surface-variant tabular-nums" aria-live="polite">
                {data.count === 1 ? '1 acción' : `${formatCount(data.count)} acciones`}
              </p>
            )}
          />
          <AuditTable
            key={requestKey}
            eventos={data.results}
            isEmpty={data.results.length === 0}
            canClear={canClear}
            onClearFilters={clearFilters}
          />
          {data.total_pages > 1 && (
            <TablePagination
              page={data.page}
              totalPages={data.total_pages}
              onPageChange={(pagina) => changeFilters({ pagina })}
            />
          )}
        </section>
      )}
    </div>
  )
}

export default Auditoria
