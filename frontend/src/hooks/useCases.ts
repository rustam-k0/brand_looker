import { useState, useEffect, useCallback } from 'react'
import type { CaseSummary } from '../types'
import {
  listCases,
  createCase as apiCreateCase,
  updateCase as apiUpdateCase,
  deleteCase as apiDeleteCase,
  attachFindings as apiAttachFindings,
  detachFindings as apiDetachFindings,
  mergeCases as apiMergeCases,
  getCase as apiGetCase,
} from '../api/client'

export function useCases() {
  const [cases, setCases] = useState<CaseSummary[]>([])
  const [loading, setLoading] = useState(true)

  const refresh = useCallback(async () => {
    try {
      const data = await listCases()
      setCases(data)
    } catch {
      // TODO: toast
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { refresh() }, [refresh])

  const createCase = useCallback(async (name?: string, comment?: string, findingIds?: number[]) => {
    const created = await apiCreateCase({ name, comment, finding_ids: findingIds })
    await refresh()
    return created
  }, [refresh])

  const updateCase = useCallback(async (id: number, data: { name?: string; comment?: string }) => {
    const updated = await apiUpdateCase(id, data)
    setCases(prev => prev.map(c => c.id === id ? { ...c, ...updated } : c))
    return updated
  }, [])

  const deleteCase = useCallback(async (id: number) => {
    await apiDeleteCase(id)
    setCases(prev => prev.filter(c => c.id !== id))
  }, [])

  const attachFindings = useCallback(async (caseId: number, findingIds: number[]) => {
    await apiAttachFindings(caseId, findingIds)
    await refresh()
  }, [refresh])

  const detachFindings = useCallback(async (caseId: number, findingIds?: number[]) => {
    await apiDetachFindings(caseId, findingIds)
    await refresh()
  }, [refresh])

  const mergeCases = useCallback(async (sourceIds: number[], targetId?: number, targetName?: string) => {
    const result = await apiMergeCases({ source_case_ids: sourceIds, target_case_id: targetId, target_name: targetName })
    await refresh()
    return result
  }, [refresh])

  const getCaseDetail = useCallback(async (id: number) => {
    return apiGetCase(id)
  }, [])

  return {
    cases,
    loading,
    refresh,
    createCase,
    updateCase,
    deleteCase,
    attachFindings,
    detachFindings,
    mergeCases,
    getCaseDetail,
  }
}
