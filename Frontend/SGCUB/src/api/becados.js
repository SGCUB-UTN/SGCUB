import { api } from './conf'
import { errorDetailFrom, saveFileResponse } from './download'

const reportEndpoint = 'finanzas/becados/'

const FILE_TYPES = {
  pdf: { type: 'application/pdf', fallback: 'reporte-becados.pdf' },
  csv: { type: 'text/csv', fallback: 'reporte-becados.csv' },
}

const buildReportParams = ({ estado, tipo, categoriaId, modalidad, mes }) => {
  const params = { estado, tipo, modalidad, mes }
  if (categoriaId) params.categoria_id = categoriaId
  return params
}

export const getReporteBecados = async (filters) => {
  const response = await api.get(reportEndpoint, { params: buildReportParams(filters) })
  return response.data
}

export const downloadReporteBecados = async (filters, format) => {
  let response
  try {
    response = await api.get(`${reportEndpoint}${format}/`, { params: buildReportParams(filters), responseType: 'blob' })
  } catch (requestError) {
    throw await errorDetailFrom(requestError)
  }
  saveFileResponse(response, FILE_TYPES[format].fallback, FILE_TYPES[format].type)
}
