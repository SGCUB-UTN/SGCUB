import { useCallback, useEffect, useState } from 'react'
import {
  activateUsuario,
  deactivateUsuario,
  getUsuarios,
  patchUsuario,
  postUsuario,
  resetUsuarioPassword,
} from '../api/usuarios'

function useUsuarios() {
  const [usuarios, setUsuarios] = useState([])
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState(null)

  const fetchUsuarios = useCallback(async () => {
    try {
      const receivedUsuarios = await getUsuarios()
      setUsuarios(receivedUsuarios)
      setError(null)
    } catch (requestError) {
      setError(requestError)
    } finally {
      setIsLoading(false)
    }
  }, [])

  const reloadUsuarios = useCallback(async () => {
    setIsLoading(true)
    await fetchUsuarios()
  }, [fetchUsuarios])

  const withRefresh = useCallback((request) => async (...args) => {
    const result = await request(...args)
    await fetchUsuarios()
    return result
  }, [fetchUsuarios])

  useEffect(() => {
    let cancelled = false
    getUsuarios()
      .then((receivedUsuarios) => {
        if (cancelled) return
        setUsuarios(receivedUsuarios)
      })
      .catch((requestError) => {
        if (!cancelled) setError(requestError)
      })
      .finally(() => {
        if (!cancelled) setIsLoading(false)
      })

    return () => {
      cancelled = true
    }
  }, [])

  return {
    usuarios,
    isLoading,
    error,
    reloadUsuarios,
    createUsuario: withRefresh(postUsuario),
    updateUsuario: withRefresh(patchUsuario),
    deactivateUsuario: withRefresh(deactivateUsuario),
    activateUsuario: withRefresh(activateUsuario),
    resetPassword: resetUsuarioPassword,
  }
}

export default useUsuarios
