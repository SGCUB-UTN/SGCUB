import { Link } from 'react-router-dom'
import { formatMoney } from '../cuota/cuotaPeriod'
import { formatNumber } from '../personas/format'
import InactiveTag from '../shared/InactiveTag'
import { ROW_LINK_CLASS, stopRowClick } from '../shared/rowLink'
import { TONOS_BADGE } from '../shared/statusTones'
import { actionIcon } from './auditFormat'

export function ActionLabel({ evento, compact = false }) {
  return (
    <span className="flex items-start gap-2.5 min-w-0">
      <span
        className={`inline-flex items-center justify-center rounded-md shrink-0 ${compact ? 'w-6 h-6' : 'w-7 h-7'} ${TONOS_BADGE[evento.tono] ?? TONOS_BADGE.neutro}`}
        aria-hidden="true"
      >
        <span className="material-symbols-outlined" style={{ fontSize: compact ? 16 : 18 }}>{actionIcon(evento.accion)}</span>
      </span>
      <span className="flex flex-col min-w-0">
        <span className="text-base font-semibold text-on-surface leading-snug">{evento.accion_nombre}</span>
        {evento.automatica && <span className="text-sm text-on-surface-variant">Automático</span>}
      </span>
    </span>
  )
}

function PersonName({ persona }) {
  return (
    <span className="inline-flex flex-wrap items-center gap-x-2 gap-y-1">
      <span className="font-medium text-on-surface">{persona.nombre}</span>
      {!persona.activo && <InactiveTag>Dado de baja</InactiveTag>}
    </span>
  )
}

export function People({ evento }) {
  const { usuario, autorizante } = evento
  if (!usuario && !autorizante) return <span className="text-on-surface-variant">Sistema</span>
  return (
    <span className="flex flex-col gap-1">
      {usuario && (
        <span className="text-on-surface-variant">Usuario: <PersonName persona={usuario} /></span>
      )}
      {autorizante && (
        <span className="text-on-surface-variant">Autorizó: <PersonName persona={autorizante} /></span>
      )}
    </span>
  )
}

export function SocioLink({ socio }) {
  if (!socio) return <span className="text-on-surface-variant">—</span>
  return (
    <span className="flex flex-col">
      <Link to={`/padron/socios/${socio.id}`} onClick={stopRowClick} className={`font-medium text-on-surface ${ROW_LINK_CLASS}`}>
        {socio.nombre}
      </Link>
      <span className="text-sm text-on-surface-variant">Socio {formatNumber(socio.numero)}</span>
    </span>
  )
}

export function Amount({ monto }) {
  if (monto === null || monto === undefined) return <span className="text-on-surface-variant">—</span>
  return <span className="font-semibold text-on-surface tabular-nums whitespace-nowrap">{formatMoney(monto)}</span>
}
