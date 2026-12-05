import { useEffect, useId, useState } from 'react'
import { Link } from 'react-router-dom'
import { getEventosAuditoria } from '../../../api/auditoria'
import AuditHistoryModal from '../../auditoria/AuditHistoryModal'
import AuditTimeline from '../../auditoria/AuditTimeline'
import { entityText } from '../../auditoria/auditFormat'
import LoadErrorBanner from '../../shared/LoadErrorBanner'
import SegmentedControl from '../../shared/SegmentedControl'
import { ListSkeleton } from '../../shared/Skeleton'
import { TEXT_BUTTON_CLASS } from '../../shared/textButton'
import { EmptyState, SecondaryButton, TabHeader } from './parts'

const MODULES = [
  { value: '', label: 'Todo' },
  { value: 'Padron', label: 'Altas, bajas y categoría' },
  { value: 'Finanzas', label: 'Finanzas' },
]

const PERSON_ENTITIES = new Set(['Socio', 'Jugador'])

const requestFor = (socioId, modulo, rutina, page) => ({
  socio_id: socioId,
  ...(modulo && { modulo }),
  ...(rutina ? { incluir_automaticas: 'true' } : { excluir_rutina: 'true' }),
  page,
})

const errorMessage = (requestError) => requestError.response?.data?.detail || 'No se pudo cargar el historial.'

export default function HistoryTab({ socioId }) {
  const routineId = useId()
  const [modulo, setModulo] = useState('')
  const [rutina, setRutina] = useState(false)
  const requestKey = JSON.stringify({ socioId, modulo, rutina })
  const [state, setState] = useState({ key: null, eventos: [], page: 0, totalPages: 0, error: '' })
  const [attempt, setAttempt] = useState(0)
  const [loadingMore, setLoadingMore] = useState(false)
  const [history, setHistory] = useState(null)
  const isLoading = state.key !== requestKey

  useEffect(() => {
    let active = true
    getEventosAuditoria(requestFor(socioId, modulo, rutina, 1))
      .then((data) => active && setState({ key: requestKey, eventos: data.results, page: data.page, totalPages: data.total_pages, error: '' }))
      .catch((requestError) => active && setState({ key: requestKey, eventos: [], page: 0, totalPages: 0, error: errorMessage(requestError) }))
    return () => { active = false }
  }, [requestKey, socioId, modulo, rutina, attempt])

  const retry = () => {
    setState((current) => ({ ...current, key: null }))
    setAttempt((current) => current + 1)
  }

  const loadMore = async () => {
    setLoadingMore(true)
    try {
      const data = await getEventosAuditoria(requestFor(socioId, modulo, rutina, state.page + 1))
      setState((current) => ({ ...current, eventos: [...current.eventos, ...data.results], page: data.page, totalPages: data.total_pages }))
    } catch (requestError) {
      setState((current) => ({ ...current, error: errorMessage(requestError) }))
    } finally {
      setLoadingMore(false)
    }
  }

  const transactionLink = (evento) => {
    const { entidad } = evento
    if (!entidad || PERSON_ENTITIES.has(entidad.tipo) || !(entidad.id || entidad.etiqueta)) return null
    return (
      <button type="button" onClick={() => setHistory(entidad)} className={`${TEXT_BUTTON_CLASS} self-start text-base`}>
        <span className="material-symbols-outlined text-[20px]" aria-hidden="true">timeline</span>
        Historial de {entityText(entidad)}
      </button>
    )
  }

  return (
    <div className="flex flex-col gap-4">
      <TabHeader
        title="Historial"
        actions={(
          <Link to={`/auditoria?socio=${socioId}&periodo=todo`} className={`${TEXT_BUTTON_CLASS} h-10 text-base`}>
            <span className="material-symbols-outlined text-[20px]" aria-hidden="true">open_in_new</span>
            Ver en Auditoría
          </Link>
        )}
      />

      <div className="flex flex-wrap items-center gap-x-6 gap-y-3">
        <SegmentedControl label="Qué mostrar" options={MODULES} value={modulo} onChange={setModulo} />
        <label htmlFor={routineId} className="inline-flex items-center gap-2.5 text-base text-on-surface cursor-pointer">
          <input
            id={routineId}
            type="checkbox"
            checked={rutina}
            onChange={(event) => setRutina(event.target.checked)}
            className="w-4 h-4 rounded accent-primary cursor-pointer shrink-0"
          />
          Incluir cuotas generadas y recargos por mora
        </label>
      </div>

      {state.error && !isLoading && state.eventos.length === 0 ? (
        <LoadErrorBanner message={state.error} onRetry={retry} />
      ) : isLoading ? (
        <ListSkeleton label="Cargando el historial..." rows={4} avatar />
      ) : state.eventos.length === 0 ? (
        <EmptyState
          icon="history"
          title="Sin movimientos registrados"
          description={modulo || rutina ? 'No hay movimientos de este tipo.' : 'Todavía no se registró ningún movimiento de esta persona.'}
        />
      ) : (
        <div className="pt-2">
          <AuditTimeline
            eventos={state.eventos}
            label="Movimientos, del más reciente al más antiguo"
            renderExtra={transactionLink}
          />
          {state.page < state.totalPages && (
            <div className="flex flex-col items-start gap-2 mt-6 pt-4 border-t border-outline-variant/30">
              {state.error && <p className="text-base text-error" role="alert">{state.error}</p>}
              <SecondaryButton icon="expand_more" onClick={loadMore} disabled={loadingMore}>
                {loadingMore ? 'Cargando...' : 'Ver movimientos anteriores'}
              </SecondaryButton>
            </div>
          )}
        </div>
      )}

      {history && <AuditHistoryModal entidad={history} opened onClose={() => setHistory(null)} />}
    </div>
  )
}
