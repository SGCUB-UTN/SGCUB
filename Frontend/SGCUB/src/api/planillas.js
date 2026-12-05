import { api } from './conf'
import { errorDetailFrom, savePdfResponse } from './download'

export const getPlanillaEstadoJugador = async (jugadorId) => {
  const { data } = await api.get(`padron/jugador/${jugadorId}/planilla/estado/`)
  return data
}

export const downloadPlanillaJugador = async (jugadorId) => {
  try {
    const response = await api.get(`padron/jugador/${jugadorId}/planilla/`, {
      responseType: 'blob',
    })
    savePdfResponse(response, `planilla_jugador_${jugadorId}.pdf`)
    return response
  } catch (error) {
    throw await errorDetailFrom(error)
  }
}

const groupSlug = (text) => String(text ?? '').trim().toLowerCase().replace(/\s+/g, '_')

export const categoriaFileSlug = (categoria, jugadorIds) => `categoria_${groupSlug(categoria.nombre)}${jugadorIds ? '_filtrado' : ''}`

export const ligaFileSlug = (liga, jugadorIds) => `liga_${groupSlug(liga.abreviatura || liga.nombre)}${jugadorIds ? '_filtrado' : ''}`

export const ligaScopeParams = (jugadorIds) => (jugadorIds ? { jugadores: jugadorIds.join(',') } : undefined)

export const downloadPlanillasCategoria = async (categoriaOrId, nombreOrIds, maybeJugadorIds) => {
  const isObject = typeof categoriaOrId === 'object' && categoriaOrId !== null
  const categoria = isObject ? categoriaOrId : { categoria_id: categoriaOrId, nombre: nombreOrIds }
  const jugadorIds = isObject ? nombreOrIds : maybeJugadorIds
  try {
    const response = await api.get(`padron/categoria/${categoria.categoria_id}/planillas/`, {
      params: ligaScopeParams(jugadorIds),
      responseType: 'blob',
    })
    const fallback = categoria.nombre
      ? `planillas_jugadores_${categoriaFileSlug(categoria, jugadorIds)}.pdf`
      : `planillas_jugadores_categoria_${categoria.categoria_id}${jugadorIds ? '_filtrado' : ''}.pdf`
    savePdfResponse(response, fallback)
    return {
      totalAptos: response.headers['x-total-aptos'],
      totalExcluidos: response.headers['x-total-excluidos'],
    }
  } catch (error) {
    throw await errorDetailFrom(error)
  }
}

export const downloadPlanillasLiga = async (liga, jugadorIds) => {
  try {
    const response = await api.get(`padron/liga/${liga.liga_id}/planillas/`, {
      params: ligaScopeParams(jugadorIds),
      responseType: 'blob',
    })
    savePdfResponse(response, `planillas_jugadores_${ligaFileSlug(liga, jugadorIds)}.pdf`)
    return {
      totalAptos: response.headers['x-total-aptos'],
      totalExcluidos: response.headers['x-total-excluidos'],
    }
  } catch (error) {
    throw await errorDetailFrom(error)
  }
}
