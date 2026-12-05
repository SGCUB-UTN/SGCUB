export const PERIODS = [
  { value: 'hoy', label: 'Hoy' },
  { value: '7d', label: 'Últimos 7 días' },
  { value: '30d', label: 'Últimos 30 días' },
  { value: 'todo', label: 'Todo' },
  { value: 'fechas', label: 'Elegir fechas' },
]

export const CUSTOM_PERIOD = 'fechas'

const DEFAULTS = {
  periodo: '30d',
  desde: '',
  hasta: '',
  modulo: '',
  accion: '',
  usuario: '',
  autorizante: '',
  socio: '',
  q: '',
  automaticas: false,
  pagina: 1,
}

const DATE_PATTERN = /^\d{4}-\d{2}-\d{2}$/
const ID_PATTERN = /^\d+$/

const pad = (value) => String(value).padStart(2, '0')

export const isoDate = (date) => `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`

const daysAgo = (today, days) => {
  const date = new Date(today)
  date.setDate(date.getDate() - days)
  return isoDate(date)
}

const textParam = (params, key) => (params.get(key) ?? '').trim()

const idParam = (params, key) => {
  const value = textParam(params, key)
  return ID_PATTERN.test(value) ? value : ''
}

const dateParam = (params, key) => {
  const value = textParam(params, key)
  return DATE_PATTERN.test(value) ? value : ''
}

export const filtersFromParams = (params) => {
  const periodo = params.get('periodo')
  const pagina = Number(params.get('pagina'))
  return {
    periodo: PERIODS.some((option) => option.value === periodo) ? periodo : DEFAULTS.periodo,
    desde: dateParam(params, 'desde'),
    hasta: dateParam(params, 'hasta'),
    modulo: textParam(params, 'modulo'),
    accion: textParam(params, 'accion'),
    usuario: idParam(params, 'usuario'),
    autorizante: idParam(params, 'autorizante'),
    socio: idParam(params, 'socio'),
    q: textParam(params, 'q'),
    automaticas: params.get('automaticas') === '1',
    pagina: Number.isInteger(pagina) && pagina > 0 ? pagina : DEFAULTS.pagina,
  }
}

export const paramsFromFilters = (filters) => {
  const params = {}
  Object.entries(DEFAULTS).forEach(([key, fallback]) => {
    const value = filters[key]
    if (key === 'desde' || key === 'hasta') {
      if (filters.periodo === CUSTOM_PERIOD && value) params[key] = value
      return
    }
    if (key === 'automaticas') {
      if (value) params[key] = '1'
      return
    }
    if (value && value !== fallback) params[key] = String(value)
  })
  return params
}

export const hasCustomFilters = (filters) => Object.keys(paramsFromFilters({ ...filters, pagina: DEFAULTS.pagina })).length > 0

const periodRange = (filters, today) => {
  if (filters.periodo === 'hoy') return { desde: isoDate(today), hasta: isoDate(today) }
  if (filters.periodo === '7d') return { desde: daysAgo(today, 6) }
  if (filters.periodo === '30d') return { desde: daysAgo(today, 29) }
  if (filters.periodo === CUSTOM_PERIOD) return { desde: filters.desde, hasta: filters.hasta }
  return {}
}

export const requestParams = (filters, today = new Date()) => {
  const params = {
    ...periodRange(filters, today),
    modulo: filters.modulo,
    accion: filters.accion,
    usuario: filters.usuario,
    autorizante: filters.autorizante,
    socio_id: filters.socio,
    q: filters.q,
    incluir_automaticas: filters.automaticas ? 'true' : '',
    page: filters.pagina,
  }
  return Object.fromEntries(Object.entries(params).filter(([, value]) => value !== '' && value !== undefined))
}

export const actionsFor = (acciones, modulo) => (modulo ? acciones.filter((accion) => accion.modulo === modulo) : acciones)
