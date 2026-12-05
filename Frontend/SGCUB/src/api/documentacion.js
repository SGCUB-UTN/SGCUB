import { api } from './conf'
import { errorDetailFrom, savePdfResponse, saveZipResponse } from './download'
import { ligaFileSlug, ligaScopeParams, categoriaFileSlug } from './planillas'

export const getDocumentos = async (personaId) => {
  const { data } = await api.get('documental/documentos/', { params: { persona_id: personaId } })
  return data
}

export const createDocumento = async (documentData) => {
  const isFormData = documentData instanceof FormData
  const { data } = await api.post('documental/documentos/', documentData, {
    headers: isFormData ? { 'Content-Type': 'multipart/form-data' } : {}
  })
  return data
}

export const deleteDocumento = async (id) => {
  await api.delete(`documental/documentos/${id}/`)
}

export const getTiposDocumento = async () => {
  const { data } = await api.get('documental/tipos/')
  return data
}

export const createTipoDocumento = async (tipo) => {
  const { data } = await api.post('documental/tipos/', tipo)
  return data
}

export const updateTipoDocumento = async (id, tipo) => {
  const { data } = await api.patch(`documental/tipos/${id}/`, tipo)
  return data
}

// Only types without documents can be deleted; the rest are disabled
export const deleteTipoDocumento = async (id) => {
  await api.delete(`documental/tipos/${id}/`)
}

export const getPlantillaDocumento = async (tipoId) => {
  const { data } = await api.get(`documental/tipos/${tipoId}/plantilla/`)
  return data
}

export const createPlantillaDocumento = async (tipoId) => {
  const { data } = await api.post(`documental/tipos/${tipoId}/plantilla/`)
  return data
}

export const deletePlantillaDocumento = async (tipoId) => {
  await api.delete(`documental/tipos/${tipoId}/plantilla/`)
}

export const updatePlantillaDocumento = async (tipoId, plantilla) => {
  const { data } = await api.patch(`documental/tipos/${tipoId}/plantilla/`, plantilla)
  return data
}

const templatePersonaEndpoint = (tipoId, personaId) => `documental/tipos/${tipoId}/plantilla/personas/${personaId}/`

const templateParams = (alcance, responsables) => {
  const params = {}
  if (alcance) params.alcance = alcance
  if (responsables?.length) params.responsables = responsables.join(',')
  return params
}

export const getPlantillaPdfBlob = async (tipoId, personaId, alcance, responsables) => {
  const { data } = await api.get(`${templatePersonaEndpoint(tipoId, personaId)}pdf/`, {
    params: templateParams(alcance, responsables),
    responseType: 'blob',
  })
  return data
}

export const downloadPlantillaPdf = async (tipoId, personaId, alcance, responsables) => {
  const response = await api.get(`${templatePersonaEndpoint(tipoId, personaId)}pdf/`, {
    params: templateParams(alcance, responsables),
    responseType: 'blob',
  })
  savePdfResponse(response, 'documento.pdf')
}

export const getPlantillaImagenBlob = async (tipoId, personaId, responsables) => {
  const { data } = await api.get(`${templatePersonaEndpoint(tipoId, personaId)}imagen/`, {
    params: templateParams(undefined, responsables),
    responseType: 'blob',
  })
  return data
}

export const getPlantillaDestinatario = async (tipoId, personaId) => {
  const { data } = await api.get(`${templatePersonaEndpoint(tipoId, personaId)}destinatario/`)
  return data
}

export const getEstadosDocumento = async () => {
  const { data } = await api.get('documental/estados/')
  return data
}

export const updateDocumento = async (id, documentData) => {
  const isFormData = documentData instanceof FormData
  const { data } = await api.patch(`documental/documentos/${id}/`, documentData, {
    headers: isFormData ? { 'Content-Type': 'multipart/form-data' } : {}
  })
  return data
}

export const getAlertasCount = async () => {
  const { data } = await api.get('documental/alertas/')
  return data
}

export const downloadZip = async (personaId, alcance) => {
  try {
    const response = await api.get(`documental/zip/${personaId}/`, {
      params: alcance ? { alcance } : undefined,
      responseType: 'blob',
    })
    return response.data
  } catch (error) {
    throw await errorDetailFrom(error)
  }
}

export const getPadronDocumental = async () => {
  const { data } = await api.get('documental/padron/')
  return data
}

export const downloadPadronDocumentalPdf = async (filters) => {
  const response = await api.get('documental/padron/reporte/', { params: filters, responseType: 'blob' })
  savePdfResponse(response, 'reporte-documental.pdf')
}

export const downloadCategoriaDocumentosZip = async (categoriaOrId, nombreOrIds, maybeJugadorIds) => {
  const isObject = typeof categoriaOrId === 'object' && categoriaOrId !== null
  const categoria = isObject ? categoriaOrId : { categoria_id: categoriaOrId, nombre: nombreOrIds }
  const jugadorIds = isObject ? nombreOrIds : maybeJugadorIds
  try {
    const response = await api.get(`documental/zip/categoria/${categoria.categoria_id}/`, {
      params: ligaScopeParams(jugadorIds),
      responseType: 'blob',
    })
    const fallback = categoria.nombre
      ? `documentacion_${categoriaFileSlug(categoria, jugadorIds)}.zip`
      : `documentacion_categoria_${categoria.categoria_id}${jugadorIds ? '_filtrado' : ''}.zip`
    saveZipResponse(response, fallback)
    return { totalVencidos: response.headers['x-documentos-vencidos'] }
  } catch (error) {
    throw await errorDetailFrom(error)
  }
}

export const downloadLigaDocumentosZip = async (liga, jugadorIds) => {
  try {
    const response = await api.get(`documental/zip/liga/${liga.liga_id}/`, {
      params: ligaScopeParams(jugadorIds),
      responseType: 'blob',
    })
    saveZipResponse(response, `documentacion_${ligaFileSlug(liga, jugadorIds)}.zip`)
    return { totalVencidos: response.headers['x-documentos-vencidos'] }
  } catch (error) {
    throw await errorDetailFrom(error)
  }
}
