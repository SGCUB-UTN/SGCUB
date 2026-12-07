const plural = (count, singular, pluralForm) => `${count} ${count === 1 ? singular : pluralForm}`

export const formatPauseEnd = (iso) =>
  new Date(iso).toLocaleString('es-AR', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' })

export const waitingForQuota = (cupo) => {
  if (!cupo) return 0
  const byPriority = cupo.pendientes_por_prioridad ?? {}
  const general = (byPriority.alta ?? 0) + (byPriority.masiva ?? 0)
  return (
    Math.max(0, general - (cupo.cupo_general_disponible ?? 0)) +
    Math.max(0, (byPriority.critica ?? 0) - (cupo.cupo_critico_disponible ?? 0))
  )
}

export const mailOutlook = (cupo, count) => {
  if (!cupo || count <= 0) return null
  if (cupo.pausado_hasta) {
    return {
      tone: 'error',
      icon: 'pause_circle',
      text: `El envío de emails está pausado hasta el ${formatPauseEnd(cupo.pausado_hasta)}. Estos emails quedan en cola y salen cuando se reanude.`,
    }
  }
  const byPriority = cupo.pendientes_por_prioridad ?? {}
  const ahead = (byPriority.critica ?? 0) + (byPriority.alta ?? 0)
  const room = Math.max(0, (cupo.cupo_general_disponible ?? 0) - (byPriority.alta ?? 0))
  if (count <= room) {
    return {
      tone: 'info',
      icon: 'schedule',
      text: ahead > 0
        ? `Salen en los próximos minutos, después de ${plural(ahead, 'email que ya está', 'emails que ya están')} en cola.`
        : 'Salen en los próximos minutos.',
    }
  }
  if (room === 0) {
    return {
      tone: 'alerta',
      icon: 'hourglass_top',
      text: 'No queda cupo de emails por hoy: estos emails salen a medida que se libere el cupo de las últimas 24 horas.',
    }
  }
  return {
    tone: 'alerta',
    icon: 'hourglass_top',
    text: `Salen ${room} ahora y ${plural(count - room, 'queda esperando', 'quedan esperando')} a que se libere el cupo de las últimas 24 horas.`,
  }
}
