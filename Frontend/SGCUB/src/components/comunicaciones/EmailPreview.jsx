import { useEffect, useRef, useState } from 'react'
import { postVistaPreviaMail } from '../../api/comunicaciones'
import { LineSkeletons, SkeletonStatus } from '../shared/Skeleton'
import { hasVariables } from './mailVariables'

function HeaderLine({ label, children }) {
  return (
    <div className="flex gap-2 min-w-0">
      <dt className="shrink-0 font-semibold text-on-surface">{label}</dt>
      <dd className="min-w-0 truncate text-on-surface-variant">{children}</dd>
    </div>
  )
}

export default function EmailPreview({ asunto, cuerpo, sample = null }) {
  const [preview, setPreview] = useState(null)
  const [error, setError] = useState('')
  const [height, setHeight] = useState(480)
  const frameRef = useRef(null)

  useEffect(() => {
    let active = true
    postVistaPreviaMail({
      asunto: asunto || '(Sin asunto)',
      contenido: cuerpo || '(El cuerpo del mensaje está vacío)',
      socio: sample?.socioId ?? null,
    })
      .then((data) => active && setPreview(data))
      .catch(() => active && setError('No pudimos armar la vista previa. Probá de nuevo en unos segundos.'))
    return () => {
      active = false
    }
  }, [asunto, cuerpo, sample?.socioId])

  const fitHeight = () => {
    const body = frameRef.current?.contentDocument?.body
    if (body) setHeight(body.scrollHeight + 8)
  }

  if (error) return <p role="alert" className="text-base text-error">{error}</p>
  if (!preview) {
    return (
      <SkeletonStatus label="Armando la vista previa..." className="flex flex-col gap-3">
        <LineSkeletons count={5} className="flex flex-col gap-3" />
      </SkeletonStatus>
    )
  }

  const personalized = hasVariables(asunto, cuerpo)

  return (
    <div className="flex flex-col gap-2">
      {personalized && (
        <p className="flex items-start gap-2 text-sm text-on-surface-variant">
          <span className="material-symbols-outlined text-[18px] text-primary shrink-0" aria-hidden="true">person</span>
          {sample?.name
            ? `Ejemplo con los datos de ${sample.name}. Cada socio recibe los suyos.`
            : 'Ejemplo con datos ficticios. Cada socio recibe los suyos.'}
        </p>
      )}
      <div className="rounded-lg border border-outline-variant/60 bg-surface-container-lowest overflow-hidden">
        <dl className="px-5 py-3 bg-surface-container-low border-b border-outline-variant/40 text-sm space-y-1">
          <HeaderLine label="De:">{preview.remitente}</HeaderLine>
          {preview.responder_a && <HeaderLine label="Responder a:">{preview.responder_a}</HeaderLine>}
          <HeaderLine label="Asunto:">{preview.asunto}</HeaderLine>
        </dl>
        <iframe
          ref={frameRef}
          title="Vista previa del mail"
          srcDoc={preview.html}
          sandbox="allow-same-origin"
          onLoad={fitHeight}
          className="block w-full border-0 bg-white"
          style={{ height }}
        />
      </div>
    </div>
  )
}
