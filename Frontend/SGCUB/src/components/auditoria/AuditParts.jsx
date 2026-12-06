import { Link } from 'react-router-dom'
import { formatMoney } from '../cuota/cuotaPeriod'
import { formatNumber } from '../personas/format'
import InactiveTag from '../shared/InactiveTag'
import { ROW_LINK_CLASS, stopRowClick } from '../shared/rowLink'
import { TONOS_BADGE } from '../shared/statusTones'
import { actionIcon, formatTime } from './auditFormat'

export const SUBHEADING_CLASS = 'text-base font-semibold text-on-surface'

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

const CATEGORY_ORIGINS = { manual: 'Cambio manual', automatica: 'Recategorización automática' }

export function People({ evento }) {
  const { usuario, autorizante } = evento
  const origin = CATEGORY_ORIGINS[evento.detalle?.origen]
  if (origin) return <span className="text-on-surface-variant">{origin}</span>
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

export function ChangesTable({ cambios }) {
  return (
    <div className="flex flex-col gap-2">
      <h4 className={SUBHEADING_CLASS}>Qué cambió</h4>
      <div className="overflow-x-auto rounded-lg border border-outline-variant/30 bg-surface-container-lowest">
        <table className="w-full text-left text-base">
          <thead>
            <tr className="border-b border-outline-variant/30 text-sm font-semibold text-on-surface-variant">
              <th scope="col" className="px-3 py-2">Dato</th>
              <th scope="col" className="px-3 py-2">Antes</th>
              <th scope="col" className="px-3 py-2">Después</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-outline-variant/20">
            {cambios.map((cambio, index) => (
              <tr key={`${cambio.campo}-${index}`}>
                <td className="px-3 py-2 text-on-surface-variant">{cambio.campo}</td>
                <td className="px-3 py-2 text-on-surface-variant">{cambio.antes || '—'}</td>
                <td className="px-3 py-2 font-medium text-on-surface">{cambio.despues || '—'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

export function ConsequenceList({ eventos }) {
  return (
    <ul className="divide-y divide-outline-variant/20 rounded-lg border border-outline-variant/30 bg-surface-container-lowest">
      {eventos.map((evento) => (
        <li key={evento.evento_id} className="grid grid-cols-[3.5rem_minmax(0,1fr)_auto] items-start gap-x-3 gap-y-1 px-3 py-2.5">
          <span className="text-base text-on-surface-variant tabular-nums">{formatTime(evento.fecha)}</span>
          <span className="flex flex-col gap-1 min-w-0">
            <ActionLabel evento={evento} compact />
            <span className="text-base text-on-surface break-words">{evento.descripcion}</span>
            {evento.motivo && <span className="text-base text-on-surface-variant">Motivo: {evento.motivo}</span>}
          </span>
          <Amount monto={evento.monto} />
        </li>
      ))}
    </ul>
  )
}
