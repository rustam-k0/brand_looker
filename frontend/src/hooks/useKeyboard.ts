import { useEffect, useRef } from 'react'

type ShortcutMap = Record<string, () => void>

export function useKeyboard(shortcuts: ShortcutMap, enabled = true) {
  const ref = useRef(shortcuts)
  ref.current = shortcuts

  useEffect(() => {
    if (!enabled) return

    const handler = (e: KeyboardEvent) => {
      // Don't fire when typing in inputs
      const tag = (e.target as HTMLElement).tagName
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return
      if ((e.target as HTMLElement).isContentEditable) return

      // Ignore when any modifier key is held (Cmd, Ctrl, Alt)
      if (e.metaKey || e.ctrlKey || e.altKey) return

      const key = e.key
      const fn = ref.current[key]
      if (fn) {
        e.preventDefault()
        fn()
      }
    }

    window.addEventListener('keydown', handler)
    return () => window.removeEventListener('keydown', handler)
  }, [enabled])
}

export const SHORTCUTS = [
  { key: 'j / ArrowDown', desc: 'Next finding' },
  { key: 'k / ArrowUp', desc: 'Previous finding' },
  { key: 'x', desc: 'Toggle selection' },
  { key: 'r', desc: 'Mark reviewed (dismiss)' },
  { key: 'c', desc: 'Confirm (create case)' },
  { key: 'a', desc: 'Assign confirmed to case' },
  { key: 'w', desc: 'Whitelist domain' },
  { key: 'Escape', desc: 'Clear / close' },
  { key: '?', desc: 'Toggle shortcuts' },
]
