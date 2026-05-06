import { useEffect, useState } from 'react'

const COMPACT_LAYOUT_QUERY = '(max-width: 900px), (hover: none) and (pointer: coarse)'

export function isCompactLayout(): boolean {
  return window.matchMedia(COMPACT_LAYOUT_QUERY).matches
}

export function useCompactLayout(): boolean {
  const [compact, setCompact] = useState(() => isCompactLayout())

  useEffect(() => {
    const media = window.matchMedia(COMPACT_LAYOUT_QUERY)
    const onChange = () => setCompact(media.matches)

    onChange()

    if (typeof media.addEventListener === 'function') {
      media.addEventListener('change', onChange)
    } else {
      media.addListener(onChange)
    }
    window.addEventListener('resize', onChange)

    return () => {
      if (typeof media.removeEventListener === 'function') {
        media.removeEventListener('change', onChange)
      } else {
        media.removeListener(onChange)
      }
      window.removeEventListener('resize', onChange)
    }
  }, [])

  return compact
}
