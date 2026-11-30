import { api } from './conf'
import { errorDetailFrom, saveFileResponse } from './download'
import { ALL_PERIODS } from '../components/finanzas/delinquencyFilters'

const reportEndpoint = 'finanzas/morosidad/'

const buildReportParams = ({ tipo, periodo, referencia, categoriaId, incluirBajas }) => {
  const isGender = typeof categoriaId === 'string' && categoriaId.startsWith('gender:')
  const byCategory = tipo === 'jugadores' && Boolean(categoriaId) && !isGender
  const byGender = tipo === 'jugadores' && isGender
  const params = { alcance: byCategory ? 'categoria' : 'activos', tipo }
  if (periodo && periodo !== ALL_PERIODS) Object.assign(params, { periodo, referencia })
  if (incluirBajas) params.bajas = '1'
  if (byCategory) params.categoria_id = categoriaId
  if (byGender) params.genero = categoriaId.replace('gender:', '')
  return params
}

export const getReporteMorosidad = async (filters) => {
  const response = await api.get(reportEndpoint, { params: buildReportParams(filters) })
  return response.data
}

const FILE_TYPES = {
  pdf: { type: 'application/pdf', fallback: 'reporte-morosidad.pdf' },
  csv: { type: 'text/csv', fallback: 'reporte-morosidad.csv' },
}

export const downloadReporteMorosidad = async (filters, format) => {
  let response
  try {
    response = await api.get(`${reportEndpoint}${format}/`, { params: buildReportParams(filters), responseType: 'blob' })
  } catch (requestError) {
    throw await errorDetailFrom(requestError)
  }
  saveFileResponse(response, FILE_TYPES[format].fallback, FILE_TYPES[format].type)
}
