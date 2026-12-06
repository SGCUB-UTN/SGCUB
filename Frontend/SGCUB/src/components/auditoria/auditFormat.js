import { isoDate } from './filterParams'

export const ACTION_ICONS = {
  PagoRegistrado: 'payments',
  PagoRevertido: 'undo',
  IngresoRegistrado: 'savings',
  IngresoAnulado: 'block',
  NotaCreditoEmitida: 'receipt_long',
  DevolucionRegistrada: 'currency_exchange',
  DevolucionCancelada: 'cancel',
  BecaOtorgada: 'volunteer_activism',
  BecaModificada: 'edit',
  BecaCancelada: 'cancel',
  BecaFinalizada: 'event_available',
  DescuentoAsignado: 'sell',
  DescuentoModificado: 'edit',
  ItemAnulado: 'remove_circle',
  CondonacionMora: 'money_off',
  RecargoAplicado: 'schedule',
  CuotaCreada: 'post_add',
  CuotaReprogramada: 'event_repeat',
  CuotaEliminada: 'delete',
  ConfiguracionVersionada: 'tune',
  ConfiguracionRevertida: 'history',
  ConfiguracionModificada: 'settings',
  CategoriaExencion: 'shield',
  CatalogoAlta: 'add_circle',
  CatalogoModificado: 'edit',
  CatalogoEliminado: 'delete',
  SocioAlta: 'how_to_reg',
  SocioBaja: 'person_remove',
  SocioReactivado: 'person_add',
  JugadorAlta: 'how_to_reg',
  JugadorBaja: 'person_remove',
  JugadorBajaParcial: 'person_remove',
  JugadorReactivado: 'person_add',
  JugadorCategoria: 'swap_vert',
  DocenteAlta: 'how_to_reg',
  DocenteBaja: 'person_remove',
  DocenteReactivado: 'person_add',
}

export const actionIcon = (accion) => ACTION_ICONS[accion] ?? 'history'

const pad = (value) => String(value).padStart(2, '0')

export const formatTime = (value) => {
  const date = new Date(value)
  return `${pad(date.getHours())}:${pad(date.getMinutes())}`
}

export const formatFullDate = (value) => {
  const date = new Date(value)
  return `${pad(date.getDate())}/${pad(date.getMonth() + 1)}/${date.getFullYear()} ${formatTime(value)}`
}

export const dayKey = (value) => isoDate(new Date(value))

const capitalize = (text) => text.charAt(0).toUpperCase() + text.slice(1)

export const dayLabel = (key, today = new Date()) => {
  const [year, month, day] = key.split('-').map(Number)
  const date = new Date(year, month - 1, day)
  const yesterday = new Date(today)
  yesterday.setDate(yesterday.getDate() - 1)
  const numeric = `${pad(day)}/${pad(month)}/${year}`
  if (key === isoDate(today)) return { title: 'Hoy', date: numeric }
  if (key === isoDate(yesterday)) return { title: 'Ayer', date: numeric }
  return { title: capitalize(date.toLocaleDateString('es-AR', { weekday: 'long' })), date: numeric }
}

export const groupByDay = (eventos) => {
  const groups = []
  eventos.forEach((evento) => {
    const key = dayKey(evento.fecha)
    const last = groups[groups.length - 1]
    if (last?.key === key) last.eventos.push(evento)
    else groups.push({ key, eventos: [evento] })
  })
  return groups
}

export const consequencesText = (count) => (count === 1 ? 'Generó 1 cambio automático' : `Generó ${count} cambios automáticos`)

export const entityText = (entidad) => {
  if (!entidad) return ''
  if (!entidad.etiqueta) return entidad.tipo_nombre
  return entidad.etiqueta.startsWith(entidad.tipo_nombre) ? entidad.etiqueta : `${entidad.tipo_nombre} · ${entidad.etiqueta}`
}

export const LEAVE_TYPES = { parcial: 'Deportiva', completa: 'Completa' }
