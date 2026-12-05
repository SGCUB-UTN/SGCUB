import { downloadCategoriaDocumentosZip } from '../api/documentacion'
import { downloadPlanillasCategoria } from '../api/planillas'
import useBulkDownloads from './useBulkDownloads'

const unwrap = (target) => (target?.categoria ? target : { categoria: target, jugadorIds: null })

const CATEGORIA_SOURCE = {
  key: (target) => {
    const { categoria, jugadorIds } = unwrap(target)
    return `${categoria?.categoria_id}-${jugadorIds ? 'filtrado' : 'todos'}`
  },
  label: (target) => {
    const { categoria, jugadorIds } = unwrap(target)
    return jugadorIds ? `${categoria.nombre} (filtrados)` : categoria.nombre
  },
  planillas: (target) => {
    const { categoria, jugadorIds } = unwrap(target)
    return downloadPlanillasCategoria(categoria, jugadorIds)
  },
  documentacion: (target) => {
    const { categoria, jugadorIds } = unwrap(target)
    return downloadCategoriaDocumentosZip(categoria, jugadorIds)
  },
}

export default function useCategoriaDownloads() {
  return useBulkDownloads(CATEGORIA_SOURCE)
}
