import { useCallback, useEffect, useState } from 'react'
import { getReportePadron } from '../api/reportesPadron'

function useReportePadron(filters) {
  const [result, setResult] = useState({ key: null, report: null, error: '' })
  const [attempt, setAttempt] = useState(0)
  const requestKey = JSON.stringify(filters)

  useEffect(() => {
    let active = true
    const key = requestKey
    getReportePadron(JSON.parse(requestKey))
      .then((report) => active && setResult({ key, report, error: '' }))
      .catch((requestError) => active && setResult({
        key,
        report: null,
        error: requestError.response?.data?.detail || 'No se pudo generar el reporte del padrón.',
      }))
    return () => { active = false }
  }, [requestKey, attempt])

  const retry = useCallback(() => {
    setResult((current) => ({ ...current, key: null }))
    setAttempt((current) => current + 1)
  }, [])

  const isLoading = result.key !== requestKey
  return { report: result.report, error: isLoading ? '' : result.error, isLoading, retry }
}

export default useReportePadron
