import { useCallback, useState } from 'react'
import useToast from './useToast'

const PLANILLAS = 'planillas'
const DOCUMENTACION = 'documentacion'

const excludedDescription = (excluded) => {
  if (excluded <= 0) return undefined
  return `No se descargaron todas las planillas: se ${excluded === 1 ? 'omitió' : 'omitieron'} ${excluded} jugador${excluded > 1 ? 'es' : ''} sin apto físico vigente.`
}

const expiredDocsDescription = (expired) => {
  if (expired <= 0) return undefined
  return `No se descargó toda la documentación: se ${expired === 1 ? 'omitió' : 'omitieron'} ${expired} documento${expired > 1 ? 's' : ''} vencido${expired > 1 ? 's' : ''}.`
}

export default function useBulkDownloads(source) {
  const { showToast } = useToast()
  const [busy, setBusy] = useState(null)

  const run = useCallback(async (kind, target) => {
    const key = `${kind}:${source.key(target)}`
    const label = source.label(target)
    setBusy(key)
    try {
      if (kind === PLANILLAS) {
        const res = await source.planillas(target)
        const excluded = Number(res?.totalExcluidos || 0)
        showToast({
          tone: excluded > 0 ? 'warning' : 'success',
          title: `Planillas de ${label} descargadas`,
          description: excludedDescription(excluded),
        })
      } else {
        const res = await source.documentacion(target)
        const expired = Number(res?.totalVencidos || 0)
        showToast({
          tone: expired > 0 ? 'warning' : 'success',
          title: `Documentación de ${label} descargada`,
          description: expiredDocsDescription(expired),
        })
      }
    } catch (err) {
      showToast({
        tone: 'error',
        title: kind === PLANILLAS ? 'No se pudieron descargar las planillas' : 'No se pudo descargar la documentación',
        description: err.response?.data?.detail
          || (kind === PLANILLAS ? 'Probá de nuevo en unos instantes.' : 'No hay documentos ni fotos cargadas para descargar.'),
      })
    } finally {
      setBusy((current) => (current === key ? null : current))
    }
  }, [source, showToast])

  const downloadPlanillas = useCallback((target) => run(PLANILLAS, target), [run])
  const downloadDocumentacion = useCallback((target) => run(DOCUMENTACION, target), [run])

  return {
    isDownloadingPlanillas: (target) => busy === `${PLANILLAS}:${source.key(target)}`,
    isDownloadingDocumentacion: (target) => busy === `${DOCUMENTACION}:${source.key(target)}`,
    downloadPlanillas,
    downloadDocumentacion,
  }
}
