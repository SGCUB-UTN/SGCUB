import { downloadLigaDocumentosZip } from '../api/documentacion'
import { downloadPlanillasLiga } from '../api/planillas'
import useBulkDownloads from './useBulkDownloads'

const LIGA_SOURCE = {
  key: ({ liga, jugadorIds }) => `${liga?.liga_id}-${jugadorIds ? 'filtrado' : 'todos'}`,
  label: ({ liga, jugadorIds }) => (jugadorIds ? `${liga.nombre} (filtrados)` : liga.nombre),
  planillas: ({ liga, jugadorIds }) => downloadPlanillasLiga(liga, jugadorIds),
  documentacion: ({ liga, jugadorIds }) => downloadLigaDocumentosZip(liga, jugadorIds),
}

export default function useLigaDownloads() {
  return useBulkDownloads(LIGA_SOURCE)
}
