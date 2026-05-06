import { useState, useEffect, useCallback, useRef } from 'react'
import type { Finding, FindingFilters } from '../types'
import { listFindings, updateFinding as apiUpdateFinding, deleteFinding as apiDeleteFinding } from '../api/client'

const PAGE_SIZE = 200

export function useFindings(filters: FindingFilters) {
  const [findings, setFindings] = useState<Finding[]>([])
  const [loading, setLoading] = useState(true)
  const [offset, setOffset] = useState(0)
  const [hasMore, setHasMore] = useState(false)
  const prevFilters = useRef(filters)
  const requestSeq = useRef(0)

  // Reset offset on filter change
  useEffect(() => {
    if (JSON.stringify(prevFilters.current) !== JSON.stringify(filters)) {
      setOffset(0)
      prevFilters.current = filters
    }
  }, [filters])

  const fetchFindings = useCallback(async () => {
    const currentRequest = ++requestSeq.current
    setLoading(true)
    try {
      const data = await listFindings({
        status: filters.status || undefined,
        source: filters.source || undefined,
        threat_level: filters.threatLevel || undefined,
        entry_status: filters.entryStatus || undefined,
        q: filters.q || undefined,
        limit: PAGE_SIZE,
        offset,
      })
      if (currentRequest !== requestSeq.current) return
      setFindings(data)
      setHasMore(data.length === PAGE_SIZE)
    } catch {
      // TODO: toast
    } finally {
      if (currentRequest === requestSeq.current) {
        setLoading(false)
      }
    }
  }, [filters, offset])

  useEffect(() => { fetchFindings() }, [fetchFindings])

  // Live updates: refresh every 10s if not already loading
  useEffect(() => {
    const timer = setInterval(() => {
      if (!loading && document.visibilityState === 'visible') fetchFindings()
    }, 10000)
    return () => clearInterval(timer)
  }, [fetchFindings, loading])

  const updateFinding = useCallback(async (id: number, data: Parameters<typeof apiUpdateFinding>[1]) => {
    const updated = await apiUpdateFinding(id, data)
    setFindings(prev => prev.map(f => f.id === id ? updated : f))
    return updated
  }, [])

  const removeFinding = useCallback((id: number) => {
    setFindings(prev => prev.filter(f => f.id !== id))
  }, [])

  const deleteFinding = useCallback(async (id: number) => {
    await apiDeleteFinding(id)
    removeFinding(id)
  }, [removeFinding])

  const nextPage = useCallback(() => setOffset(o => o + PAGE_SIZE), [])
  const prevPage = useCallback(() => setOffset(o => Math.max(0, o - PAGE_SIZE)), [])

  return {
    findings,
    loading,
    offset,
    hasMore,
    pageNum: Math.floor(offset / PAGE_SIZE) + 1,
    nextPage,
    prevPage,
    updateFinding,
    deleteFinding,
    removeFinding,
    refresh: fetchFindings,
  }
}
