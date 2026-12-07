import { useEffect } from 'react'
import { useFocusReturn, useFocusTrap } from '@mantine/hooks'

export default function useDialogFocus(isOpen, onClose) {
  const trapRef = useFocusTrap(isOpen)
  useFocusReturn({ opened: isOpen })

  useEffect(() => {
    if (!isOpen) return undefined
    const handleKeyDown = (event) => {
      if (event.key === 'Escape') onClose?.()
    }
    document.addEventListener('keydown', handleKeyDown)
    return () => document.removeEventListener('keydown', handleKeyDown)
  }, [isOpen, onClose])

  return trapRef
}
