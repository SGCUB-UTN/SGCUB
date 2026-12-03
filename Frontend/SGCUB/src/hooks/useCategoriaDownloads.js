import { downloadCategoriaDocumentosZip } from '../api/documentacion'
import { downloadPlanillasCategoria } from '../api/planillas'
import useBulkDownloads from './useBulkDownloads'

const CATEGORIA_SOURCE = {
  key: (categoria) => categoria?.categoria_id,
  label: (categoria) => categoria.nombre,
  planillas: (categoria) => downloadPlanillasCategoria(categoria.categoria_id, categoria.nombre),
  documentacion: (categoria) => downloadCategoriaDocumentosZip(categoria.categoria_id, categoria.nombre),
}

export default function useCategoriaDownloads() {
  return useBulkDownloads(CATEGORIA_SOURCE)
}
