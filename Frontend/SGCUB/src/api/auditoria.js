import { api } from './conf'
import { errorDetailFrom, saveFileResponse } from './download'

const endpoint = 'auditoria/'

const FILE_TYPES = {
  pdf: { type: 'application/pdf', fallback: 'auditoria.pdf' },
  csv: { type: 'text/csv', fallback: 'auditoria.csv' },
}

export const getEventosAuditoria = async (params) => {
  const response = await api.get(`${endpoint}eventos/`, { params })
  return response.data
}

export const getEventoAuditoria = async (eventoId) => {
  const response = await api.get(`${endpoint}eventos/${eventoId}/`)
  return response.data
}

export const getHistorialAuditoria = async ({ tipo, id, etiqueta }) => {
  const params = id ? { entidad_tipo: tipo, entidad_id: id } : { entidad_tipo: tipo, etiqueta }
  const response = await api.get(`${endpoint}historial/`, { params })
  return response.data
}

export const getOpcionesAuditoria = async () => {
  const response = await api.get(`${endpoint}opciones/`)
  return response.data
}

export const downloadEventosAuditoria = async (params, format) => {
  let response
  try {
    response = await api.get(`${endpoint}eventos/${format}/`, { params, responseType: 'blob' })
  } catch (requestError) {
    throw await errorDetailFrom(requestError)
  }
  saveFileResponse(response, FILE_TYPES[format].fallback, FILE_TYPES[format].type)
}
