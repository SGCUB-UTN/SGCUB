import { formatShortPeriod } from '../shared/periodFormat'

export const TABS = [
  { value: 'vigentes', label: 'Activas', states: ['Vigente', 'Programada'], empty: 'No hay becas activas para los filtros elegidos.' },
  { value: 'canceladas', label: 'Canceladas', states: ['Cancelada'], empty: 'No hay becas canceladas para los filtros elegidos.' },
  { value: 'finalizadas', label: 'Finalizadas', states: ['Finalizada'], empty: 'No hay becas finalizadas para los filtros elegidos.' },
]

export const SCHEDULED = 'Programada'

export const AFFILIATIONS = [
  { value: 'todos', label: 'Socios y jugadores' },
  { value: 'socios', label: 'Solo socios' },
  { value: 'jugadores', label: 'Solo jugadores' },
]

export const MODES = [
  { value: 'todas', label: 'Porcentaje y monto fijo' },
  { value: 'porcentaje', label: 'Porcentaje' },
  { value: 'monto', label: 'Monto fijo' },
]

export const PLAYERS = 'jugadores'
export const SOCIOS = 'socios'

const pad = (value) => String(value).padStart(2, '0')

export const currentMonth = () => {
  const today = new Date()
  return `${today.getFullYear()}-${pad(today.getMonth() + 1)}`
}

const DEFAULTS = { estado: 'vigentes', tipo: 'todos', categoriaId: '', modalidad: 'todas' }

const URL_KEYS = { estado: 'estado', tipo: 'tipo', categoriaId: 'categoria', modalidad: 'modalidad', mes: 'mes' }

const allowed = (options, value, fallback) => (options.some((option) => option.value === value) ? value : fallback)

export const filtersFromParams = (params) => {
  const categoriaId = params.get(URL_KEYS.categoriaId) ?? ''
  const mes = params.get(URL_KEYS.mes) ?? ''
  const tipo = allowed(AFFILIATIONS, params.get(URL_KEYS.tipo), DEFAULTS.tipo)
  return {
    estado: allowed(TABS, params.get(URL_KEYS.estado), DEFAULTS.estado),
    tipo,
    categoriaId: tipo !== SOCIOS && /^\d+$/.test(categoriaId) ? categoriaId : '',
    modalidad: allowed(MODES, params.get(URL_KEYS.modalidad), DEFAULTS.modalidad),
    mes: /^\d{4}-\d{2}$/.test(mes) ? mes : currentMonth(),
  }
}

export const paramsFromFilters = (filters) => {
  const params = {}
  Object.entries(URL_KEYS).forEach(([field, key]) => {
    const value = filters[field]
    const isDefault = field === 'mes' ? value === currentMonth() : value === DEFAULTS[field]
    if (value && !isDefault) params[key] = value
  })
  return params
}

export const hasCustomFilters = (filters) => Object.keys(paramsFromFilters({ ...filters, estado: DEFAULTS.estado })).length > 0

export const profilePath = (row) => (
  row.jugador_id
    ? `/padron/jugadores/${row.jugador_id}?tab=financiero`
    : `/padron/socios/${row.socio_id}?tab=financiero`
)

export const appliedText = (row) => {
  const last = row.ultimo_periodo_aplicado
  if (!last) return 'Sin aplicar'
  const start = formatShortPeriod(row.periodo_desde)
  return last === row.periodo_desde ? start : `${start} a ${formatShortPeriod(last)}`
}

export const validityText = (row) => {
  const start = formatShortPeriod(row.periodo_desde)
  if (!row.periodo_hasta) return `Desde ${start}`
  if (row.periodo_hasta === row.periodo_desde) return start
  return `${start} a ${formatShortPeriod(row.periodo_hasta)}`
}
