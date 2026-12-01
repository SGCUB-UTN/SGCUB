import { api } from './conf'
import { savePdfResponse } from './download'

export const getPlanillaEstadoJugador = async (jugadorId) => {
  const { data } = await api.get(`padron/jugador/${jugadorId}/planilla/estado/`)
  return data
}

export const downloadPlanillaJugador = async (jugadorId) => {
  const response = await api.get(`padron/jugador/${jugadorId}/planilla/`, {
    responseType: 'blob',
  })
  savePdfResponse(response, `planilla_jugador_${jugadorId}.pdf`)
  return response
}

export const downloadPlanillasCategoria = async (categoriaId, categoriaNombre = '') => {
  const response = await api.get(`padron/categoria/${categoriaId}/planillas/`, {
    responseType: 'blob',
  })
  const fallback = categoriaNombre
    ? `planillas_jugadores_${categoriaNombre.toLowerCase().replace(/\s+/g, '_')}.pdf`
    : `planillas_jugadores_categoria_${categoriaId}.pdf`
  savePdfResponse(response, fallback)
  return {
    totalAptos: response.headers['x-total-aptos'],
    totalExcluidos: response.headers['x-total-excluidos'],
  }
}
