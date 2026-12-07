import { useEffect, useState } from 'react'
import { getCupoMails } from '../../api/comunicaciones'
import { mailOutlook } from './mailOutlook'

const TONE_CLASSES = {
  info: 'border-outline-variant/40 bg-surface-container-low text-on-surface [&>.icon]:text-primary',
  alerta: 'border-amber-200 bg-amber-50 text-amber-900 [&>.icon]:text-amber-700',
  error: 'border-error/30 bg-error-container/40 text-on-error-container [&>.icon]:text-error',
}

export default function MailDispatchNotice({ count }) {
  const [cupo, setCupo] = useState(null)

  useEffect(() => {
    let active = true
    getCupoMails()
      .then((data) => active && setCupo(data))
      .catch(() => active && setCupo(null))
    return () => {
      active = false
    }
  }, [])

  const outlook = mailOutlook(cupo, count)
  if (!outlook) return null

  return (
    <p role="status" className={`flex items-start gap-2 rounded-md border px-3 py-2.5 text-sm ${TONE_CLASSES[outlook.tone]}`}>
      <span className="icon material-symbols-outlined shrink-0" style={{ fontSize: 20 }} aria-hidden="true">{outlook.icon}</span>
      <span>{outlook.text}</span>
    </p>
  )
}
