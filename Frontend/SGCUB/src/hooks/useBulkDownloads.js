import { useCallback, useState } from 'react'
import useToast from './useToast'

const PLANILLAS = 'planillas'
const DOCUMENTACION = 'documentacion'

const excludedDescription = (excluded) => {
  if (excluded <= 0) return undefined
  return `Se ${excluded === 1 ? 'omitió' : 'omitieron'} ${excluded} jugador${excluded > 1 ? 'es' : ''} sin apto físico vigente.`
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
        showToast({
          tone: 'success',
          title: `Planillas de ${label} descargadas`,
          description: excludedDescription(Number(res?.totalExcluidos || 0)),
        })
      } else {
        await source.documentacion(target)
        showToast({ tone: 'success', title: `Documentación de ${label} descargada` })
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
