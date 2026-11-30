// "30123456" -> "30.123.456"
export const formatDni = (dni) => (/^\d+$/.test(dni ?? '') ? Number(dni).toLocaleString('es-AR') : dni || '—')
