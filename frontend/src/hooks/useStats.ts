import { useState, useEffect, useCallback } from 'react'
import type { StatsResponse } from '../types'
import { getStats } from '../api/client'

export function useStats() {
  const [stats, setStats] = useState<StatsResponse | null>(null)
  const [loading, setLoading] = useState(true)

  const refresh = useCallback(async () => {
    try {
      const data = await getStats()
      setStats(data)
    } catch {
      // silently fail for stats
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { refresh() }, [refresh])

  return { stats, loading, refresh }
}
