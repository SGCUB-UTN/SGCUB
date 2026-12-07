export const formatFileSize = (bytes) => {
  if (bytes == null) return '—'
  const megabytes = bytes / (1024 * 1024)
  if (megabytes >= 1) return `${megabytes.toLocaleString('es-AR', { maximumFractionDigits: 1 })} MB`
  return `${Math.max(1, Math.round(bytes / 1024)).toLocaleString('es-AR')} KB`
}
