import { api } from './conf'

const endpoint = 'auditoria/'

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
