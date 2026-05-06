import { useEffect } from 'react'

interface Props {
  src: string
  onClose: () => void
}

export default function ScreenshotViewer({ src, onClose }: Props) {
  useEffect(() => {
    const handleEsc = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', handleEsc)
    return () => window.removeEventListener('keydown', handleEsc)
  }, [onClose])

  return (
    <div className="screenshot-overlay" onClick={onClose}>
      <img src={src} alt="Screenshot" onClick={(e) => e.stopPropagation()} />
    </div>
  )
}
