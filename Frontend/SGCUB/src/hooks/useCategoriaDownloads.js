import { useCallback, useState } from 'react'
import { downloadCategoriaDocumentosZip } from '../api/documentacion'
import { downloadPlanillasCategoria } from '../api/planillas'
import useToast from './useToast'

export default function useCategoriaDownloads() {
  const { showToast } = useToast()
  const [downloadingPlanillasId, setDownloadingPlanillasId] = useState(null)
  const [downloadingZipId, setDownloadingZipId] = useState(null)

  const downloadPlanillas = useCallback(async (categoria) => {
    if (!categoria?.categoria_id) return
    setDownloadingPlanillasId(categoria.categoria_id)
    try {
      const res = await downloadPlanillasCategoria(categoria.categoria_id, categoria.nombre)
      const excluded = Number(res?.totalExcluidos || 0)
      const description = excluded > 0
        ? `Se ${excluded === 1 ? 'omitió' : 'omitieron'} ${excluded} jugador${excluded > 1 ? 'es' : ''} sin apto físico vigente.`
        : undefined
      showToast({
        tone: 'success',
        title: `Planillas de ${categoria.nombre} descargadas`,
        description,
      })
    } catch (err) {
      showToast({
        tone: 'error',
        title: 'No se pudieron descargar las planillas',
        description: err.response?.data?.detail || 'Probá de nuevo en unos instantes.',
      })
    } finally {
      setDownloadingPlanillasId(null)
    }
  }, [showToast])

  const downloadDocumentacionZip = useCallback(async (categoria) => {
    if (!categoria?.categoria_id) return
    setDownloadingZipId(categoria.categoria_id)
    try {
      await downloadCategoriaDocumentosZip(categoria.categoria_id, categoria.nombre)
      showToast({
        tone: 'success',
        title: `Documentación de ${categoria.nombre} descargada`,
      })
    } catch (err) {
      showToast({
        tone: 'error',
        title: 'No se pudo descargar la documentación',
        description: err.response?.data?.detail || 'No hay documentos o fotos cargadas para esta categoría.',
      })
    } finally {
      setDownloadingZipId(null)
    }
  }, [showToast])

  return {
    downloadingPlanillasId,
    downloadingZipId,
    downloadPlanillas,
    downloadDocumentacionZip,
  }
}
