export const ALL_PERIODS = 'todos'

export const PERIOD_TYPES = [
  { value: ALL_PERIODS, label: 'Todos los períodos' },
  { value: 'mensual', label: 'Un mes' },
  { value: 'trimestral', label: 'Un trimestre' },
  { value: 'anual', label: 'Un año' },
]

export const PLAYERS = 'jugadores'

export const AFFILIATIONS = [
  { value: 'todos', label: 'Socios y jugadores' },
  { value: 'socios', label: 'Solo socios' },
  { value: PLAYERS, label: 'Solo jugadores' },
]

const YEARS_BACK = 4

const currentQuarter = (date) => Math.floor(date.getMonth() / 3) + 1

export const defaultReference = (periodType, today = new Date()) => {
  if (periodType === ALL_PERIODS) return ''
  const year = today.getFullYear()
  if (periodType === 'mensual') return `${year}-${String(today.getMonth() + 1).padStart(2, '0')}`
  if (periodType === 'trimestral') return `${year}-T${currentQuarter(today)}`
  return String(year)
}

export const QUARTERS = [1, 2, 3, 4].map((quarter) => ({ value: quarter, label: `${quarter}° trimestre` }))

export const yearOptions = (today = new Date()) => {
  const year = today.getFullYear()
  return Array.from({ length: YEARS_BACK + 1 }, (_, index) => String(year - index))
}

export const lastQuarterOf = (year, today = new Date()) => (Number(year) === today.getFullYear() ? currentQuarter(today) : 4)

export const parseQuarterReference = (reference) => {
  const [year, quarter] = String(reference).split('-T')
  return { year, quarter: Number(quarter) }
}

export const quarterReference = (year, quarter) => `${year}-T${Math.min(quarter, lastQuarterOf(year))}`

export const profilePath = (row) => (
  row.jugador_id
    ? `/padron/jugadores/${row.jugador_id}?tab=financiero`
    : `/padron/socios/${row.socio_id}?tab=financiero`
)

const URL_KEYS = { periodo: 'periodo', referencia: 'referencia', tipo: 'tipo', categoriaId: 'categoria', incluirBajas: 'bajas' }

const REFERENCE_PATTERNS = { mensual: /^\d{4}-\d{2}$/, trimestral: /^\d{4}-T[1-4]$/, anual: /^\d{4}$/ }

const allowed = (options, value, fallback) => (options.some((option) => option.value === value) ? value : fallback)

export const filtersFromParams = (params) => {
  const periodo = allowed(PERIOD_TYPES, params.get(URL_KEYS.periodo), ALL_PERIODS)
  const referencia = params.get(URL_KEYS.referencia) ?? ''
  const tipo = allowed(AFFILIATIONS, params.get(URL_KEYS.tipo), 'todos')
  const categoriaId = params.get(URL_KEYS.categoriaId) ?? ''
  return {
    periodo,
    referencia: periodo === ALL_PERIODS ? '' : (REFERENCE_PATTERNS[periodo].test(referencia) ? referencia : defaultReference(periodo)),
    tipo,
    categoriaId: tipo !== 'socios' && /^(\d+|gender:[MF])$/.test(categoriaId) ? categoriaId : '',
    incluirBajas: params.get(URL_KEYS.incluirBajas) === '1',
  }
}

export const paramsFromFilters = (filters) => {
  const params = {}
  if (filters.periodo !== ALL_PERIODS) {
    params[URL_KEYS.periodo] = filters.periodo
    params[URL_KEYS.referencia] = filters.referencia
  }
  if (filters.tipo !== 'todos') params[URL_KEYS.tipo] = filters.tipo
  if (filters.categoriaId) params[URL_KEYS.categoriaId] = filters.categoriaId
  if (filters.incluirBajas) params[URL_KEYS.incluirBajas] = '1'
  return params
}
