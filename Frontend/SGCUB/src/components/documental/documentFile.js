export const FILE_MISSING_TOAST = {
  tone: 'error',
  title: 'No se encontró el archivo',
  description: 'El archivo ya no existe o fue eliminado del servidor.',
}

const getMediaUrl = (path) => {
  if (path.startsWith('http')) return path
  const baseUrl = import.meta.env.VITE_API_URL || 'http://localhost:8000/api/'
  return `${baseUrl.replace(/\/api\/?$/, '')}${path}`
}

export const openFile = async (path, onMissing) => {
  const url = getMediaUrl(path)
  try {
    const response = await fetch(url, { method: 'HEAD' })
    if (response.ok) window.open(url, '_blank')
    else onMissing?.()
  } catch {
    onMissing?.()
  }
}

const getFilenameFromPath = (path) => {
  const clean = (path || '').split('?')[0].split('/').pop()
  return clean ? decodeURIComponent(clean) : 'documento'
}

export const downloadFile = async (path, filename, onMissing) => {
  const url = getMediaUrl(path)
  try {
    const response = await fetch(url)
    if (!response.ok) {
      onMissing?.()
      return
    }
    const blob = await response.blob()
    const objectUrl = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = objectUrl
    link.download = filename || getFilenameFromPath(path)
    document.body.appendChild(link)
    link.click()
    link.remove()
    setTimeout(() => URL.revokeObjectURL(objectUrl), 500)
  } catch {
    onMissing?.()
  }
}
