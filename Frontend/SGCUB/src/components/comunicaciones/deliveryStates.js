export const NOTIFICATION_BADGES = {
  PROGRAMADA: { label: 'En cola', tono: 'info', icon: 'schedule' },
  ENVIADA: { label: 'Enviada', tono: 'ok', icon: 'check_circle' },
  FALLIDA: { label: 'Fallida', tono: 'error', icon: 'error' },
  CANCELADA: { label: 'Cancelada', tono: 'neutro', icon: 'block' },
}

export const DELIVERY_BADGES = {
  PROGRAMADA: { label: 'En cola', tono: 'info', icon: 'schedule' },
  ENVIADA: { label: 'Enviado', tono: 'ok', icon: 'check_circle' },
  FALLIDA: { label: 'Fallido', tono: 'error', icon: 'error' },
  CANCELADA: { label: 'Cancelado', tono: 'neutro', icon: 'block' },
}

export const stateBadge = (badges, estado) => badges[estado] ?? { label: estado || '—', tono: 'neutro', icon: 'info' }

export const deliveryCounts = (envios = []) => {
  const count = (estado) => envios.filter((envio) => envio.estado === estado).length
  return {
    total: envios.length,
    enCola: count('PROGRAMADA'),
    enviados: count('ENVIADA'),
    fallidos: count('FALLIDA'),
    cancelados: count('CANCELADA'),
  }
}

export const deliveryBreakdown = (counts) =>
  [
    counts.enviados > 0 && `${counts.enviados} ${counts.enviados === 1 ? 'enviado' : 'enviados'}`,
    counts.enCola > 0 && `${counts.enCola} en cola`,
    counts.fallidos > 0 && `${counts.fallidos} ${counts.fallidos === 1 ? 'fallido' : 'fallidos'}`,
    counts.cancelados > 0 && `${counts.cancelados} ${counts.cancelados === 1 ? 'cancelado' : 'cancelados'}`,
  ]
    .filter(Boolean)
    .join(' · ')

const formatSentAt = (iso) =>
  new Date(iso).toLocaleString('es-AR', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' })

const failureReason = (detail) => {
  const text = detail || ''
  if (/5\.1\.1|does not exist|no existe/i.test(text)) return 'La dirección de email no existe. Corregila en la ficha del socio.'
  if (text.startsWith('Falló después de')) return 'No se pudo enviar después de varios intentos. Revisá la dirección de email.'
  if (/^\d{3} /.test(text)) return 'El servidor de email rechazó el envío.'
  return text || 'No se pudo enviar.'
}

export const deliveryDetail = (envio) => {
  if (envio.estado === 'ENVIADA') {
    return { text: envio.fecha_envio ? `Enviado el ${formatSentAt(envio.fecha_envio)}` : 'Enviado', tone: 'muted' }
  }
  if (envio.estado === 'PROGRAMADA') {
    return {
      text: envio.intentos > 0 ? 'Hubo un problema temporal con el servidor de email. Se vuelve a intentar solo.' : 'Sale en el próximo despacho.',
      tone: 'muted',
    }
  }
  if (envio.estado === 'CANCELADA') {
    return { text: `No se envió: ${(envio.detalle_fallo || 'dejó de corresponder').replace(/^./, (c) => c.toLowerCase())}.`, tone: 'muted' }
  }
  return { text: failureReason(envio.detalle_fallo), tone: 'error', title: envio.detalle_fallo || undefined }
}
