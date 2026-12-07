import { api } from './conf'

const comunicacionesEndpoint = 'comunicaciones/'

export const getComunicacionesKPIs = async () => {
  const response = await api.get(`${comunicacionesEndpoint}resumen/`)
  return response.data
}

export const getHistorialNotificaciones = async () => {
  const response = await api.get(`${comunicacionesEndpoint}notificacion/`, { params: { canal: 'MAIL' } })
  return response.data
}

export const getNotificacionById = async (id) => {
  const response = await api.get(`${comunicacionesEndpoint}notificacion/${id}/`)
  return response.data
}

export const postEnviarNotificacion = async (payload) => {
  const notificacionBody = {
    titulo: payload.titulo || payload.asunto || 'Notificación institucional',
    asunto: payload.asunto || payload.titulo || '',
    contenido: payload.contenido || payload.cuerpo || '',
    estado: 'PROGRAMADA',
    envios: payload.envios || [],
  }

  const response = await api.post(`${comunicacionesEndpoint}notificacion/`, notificacionBody)
  return response.data
}

export const postCancelarColaNotificacion = async (id, envioIds) => {
  const body = envioIds ? { envios: envioIds } : {}
  const response = await api.post(`${comunicacionesEndpoint}notificacion/${id}/cancelar-cola/`, body)
  return response.data
}

export const getCupoMails = async () => {
  const response = await api.get(`${comunicacionesEndpoint}cupo/`)
  return response.data
}

export const getContactosMail = async (socioIds = null) => {
  const params = socioIds ? { socios: socioIds.join(',') } : undefined
  const response = await api.get(`${comunicacionesEndpoint}contactos-mail/`, { params })
  return response.data
}

export const postVistaPreviaMail = async ({ asunto, contenido, socio = null }) => {
  const response = await api.post(`${comunicacionesEndpoint}vista-previa/`, { asunto, contenido, socio })
  return response.data
}
