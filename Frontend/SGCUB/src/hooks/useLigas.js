import { useEffect, useState } from 'react'
import { getLigas } from '../api/ligas'

function useLigas() {
  const [ligas, setLigas] = useState([])

  useEffect(() => {
    let active = true
    getLigas()
      .then((received) => active && setLigas(received))
      .catch(() => active && setLigas([]))
    return () => { active = false }
  }, [])

  return ligas
}

export default useLigas
