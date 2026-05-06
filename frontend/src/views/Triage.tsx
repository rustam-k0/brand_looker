import { useState, useCallback, useEffect, useRef } from 'react'
import type { Finding, FindingFilters, CaseSummary, Toast, StatsResponse } from '../types'
import { useFindings } from '../hooks/useFindings'
import { useKeyboard } from '../hooks/useKeyboard'
import { useCompactLayout } from '../hooks/useCompactLayout'
import FindingRow from '../components/FindingRow'
import FindingDetail from '../components/FindingDetail'
import ConfirmDialog from '../components/ConfirmDialog'
import ScreenshotViewer from '../components/ScreenshotViewer'
import Modal from '../components/Modal'
import { addToWhitelist, createManualFinding } from '../api/client'

interface Props {
  initialFilters?: Partial<FindingFilters>
  initialFindingId?: number
  cases: CaseSummary[]
  stats: StatsResponse | null
  onCaseCreated: (name: string, findingIds: number[]) => Promise<CaseSummary>
  onAttachToCase: (caseId: number, findingIds: number[]) => Promise<void>
  onToast: (t: Omit<Toast, 'id'>) => void
  refreshCases: () => void
  onUrlChange: (findingId: number | null) => void
}

const DEFAULT_FILTERS: FindingFilters = {
  status: '',
  source: '',
  threatLevel: '',
  entryStatus: '',
  q: '',
}

export default function Triage({ initialFilters, initialFindingId, cases, stats, onCaseCreated, onAttachToCase, onToast, refreshCases, onUrlChange }: Props) {
  const isCompact = useCompactLayout()
  const [filters, setFilters] = useState<FindingFilters>(() => {
    const base = initialFilters || {}
    const merged = { ...DEFAULT_FILTERS, ...base }
    // Ensure q is a string
    if (typeof merged.q !== 'string') merged.q = ''
    return merged
  })
  const {
    findings, loading, offset, hasMore, pageNum,
    nextPage, prevPage, updateFinding, deleteFinding, removeFinding, refresh,
  } = useFindings(filters)

  const [activeId, setActiveId] = useState<number | null>(initialFindingId ?? null)
  const [cursorIdx, setCursorIdx] = useState(0)
  const [selected, setSelected] = useState<Set<number>>(new Set())
  const [confirmTarget, setConfirmTarget] = useState<Finding | null>(null)
  const [assignTarget, setAssignTarget] = useState<Finding | null>(null)
  const [screenshot, setScreenshot] = useState<string | null>(null)
  const [showAddFinding, setShowAddFinding] = useState(false)
  const [addUrl, setAddUrl] = useState('')
  const [addComment, setAddComment] = useState('')
  const [adding, setAdding] = useState(false)
  const listRef = useRef<HTMLDivElement>(null)
  const splitListRef = useRef<HTMLDivElement>(null)
  
  const handleMouseDown = useCallback((e: React.MouseEvent) => {
    e.preventDefault()
    const startX = e.clientX
    const startWidth = splitListRef.current?.getBoundingClientRect().width || 400
    
    const onMouseMove = (moveEvent: MouseEvent) => {
      if (!splitListRef.current) return
      const newWidth = Math.max(300, startWidth + (moveEvent.clientX - startX))
      splitListRef.current.style.setProperty('--list-width', `${newWidth}px`)
    }
    
    const onMouseUp = () => {
      document.removeEventListener('mousemove', onMouseMove)
      document.removeEventListener('mouseup', onMouseUp)
    }
    
    document.addEventListener('mousemove', onMouseMove)
    document.addEventListener('mouseup', onMouseUp)
  }, [])

  // Local state for search input to allow debouncing
  const [searchQuery, setSearchQuery] = useState(filters.q)

  // (filters are not persisted across sessions — always start fresh)

  // Apply initial filters when they change
  useEffect(() => {
    if (initialFilters) {
      setFilters(f => ({ ...f, ...initialFilters }))
      if (initialFilters.q !== undefined && initialFilters.q !== searchQuery) {
        setSearchQuery(initialFilters.q)
      }
    }
  }, [initialFilters])

  // Debounce search query
  useEffect(() => {
    const timer = setTimeout(() => {
      setFilters(f => ({ ...f, q: searchQuery }))
    }, 400)
    return () => clearTimeout(timer)
  }, [searchQuery])

  // Reset cursor when findings change
  useEffect(() => {
    setCursorIdx(0)
    // Only auto-select first item if NOT on mobile
    if (findings.length > 0 && activeId == null && !isCompact) {
      setActiveId(findings[0].id)
    }
  }, [findings.length, isCompact]) // eslint-disable-line

  // Sync activeId with initialFindingId from props
  useEffect(() => {
    setActiveId(initialFindingId ?? null)
  }, [initialFindingId])

  const activeFinding = findings.find(f => f.id === activeId) ?? null

  const advanceAfterRemove = useCallback((removedId: number) => {
    const idx = findings.findIndex(f => f.id === removedId)
    const next = findings[idx + 1] || findings[idx - 1]
    setActiveId(next?.id ?? null)
    setCursorIdx(Math.min(idx, findings.length - 2))
  }, [findings])

  const handleStatusChange = useCallback(async (findingId: number, status: string) => {
    try {
      await updateFinding(findingId, { status })
      onToast({ message: `Marked as ${status.replace('_', ' ')}`, type: 'success' })
      if (filters.status && filters.status !== status) {
        removeFinding(findingId)
        advanceAfterRemove(findingId)
      }
    } catch (e) {
      onToast({ message: `Failed: ${e instanceof Error ? e.message : 'Unknown error'}`, type: 'error' })
    }
  }, [updateFinding, removeFinding, advanceAfterRemove, filters.status, onToast])

  // Confirm finding + create/attach case
  const handleConfirmSubmit = useCallback(async (mode: 'new' | 'existing', caseId?: number, caseName?: string) => {
    if (!confirmTarget) return
    try {
      await updateFinding(confirmTarget.id, { status: 'confirmed' })
      if (mode === 'new') {
        const newCase = await onCaseCreated(caseName || 'New Case', [confirmTarget.id])
        onToast({ message: `Confirmed & case "${newCase.name}" created`, type: 'success' })
      } else if (caseId) {
        await onAttachToCase(caseId, [confirmTarget.id])
        onToast({ message: 'Confirmed & attached to case', type: 'success' })
      }
      refreshCases()
      setConfirmTarget(null)
      if (filters.status && filters.status !== 'confirmed') {
        removeFinding(confirmTarget.id)
        advanceAfterRemove(confirmTarget.id)
      }
    } catch (e) {
      onToast({ message: `Failed: ${e instanceof Error ? e.message : 'Unknown error'}`, type: 'error' })
    }
  }, [confirmTarget, updateFinding, onCaseCreated, onAttachToCase, onToast, refreshCases, filters.status, removeFinding, advanceAfterRemove])

  // Assign already-confirmed finding to case
  const handleAssignSubmit = useCallback(async (mode: 'new' | 'existing', caseId?: number, caseName?: string) => {
    if (!assignTarget) return
    try {
      if (mode === 'new') {
        const newCase = await onCaseCreated(caseName || 'New Case', [assignTarget.id])
        onToast({ message: `Case "${newCase.name}" created`, type: 'success' })
      } else if (caseId) {
        await onAttachToCase(caseId, [assignTarget.id])
        onToast({ message: 'Attached to case', type: 'success' })
      }
      refreshCases()
      setAssignTarget(null)
      refresh()
    } catch (e) {
      onToast({ message: `Failed: ${e instanceof Error ? e.message : 'Unknown error'}`, type: 'error' })
    }
  }, [assignTarget, onCaseCreated, onAttachToCase, onToast, refreshCases, refresh])

  const handleWhitelist = useCallback(async (finding: Finding) => {
    if (!finding.domain) return
    try {
      await addToWhitelist({ domain: finding.domain, finding_id: finding.id, entry_type: 'false_positive' })
      onToast({ message: `${finding.domain} whitelisted`, type: 'success' })
      removeFinding(finding.id)
      advanceAfterRemove(finding.id)
    } catch (e) {
      onToast({ message: `Failed: ${e instanceof Error ? e.message : 'Unknown error'}`, type: 'error' })
    }
  }, [onToast, removeFinding, advanceAfterRemove])

  const handleDelete = useCallback(async (finding: Finding) => {
    try {
      advanceAfterRemove(finding.id)
      await deleteFinding(finding.id)
      onToast({ message: 'Finding deleted', type: 'info' })
    } catch (e) {
      onToast({ message: `Failed: ${e instanceof Error ? e.message : 'Unknown error'}`, type: 'error' })
    }
  }, [deleteFinding, advanceAfterRemove, onToast])

  const toggleSelect = useCallback((id: number) => {
    setSelected(prev => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }, [])

  const clearSelection = useCallback(() => setSelected(new Set()), [])

  const bulkAction = useCallback(async (status: string) => {
    const ids = Array.from(selected)
    try {
      await Promise.all(ids.map(id => updateFinding(id, { status })))
      onToast({ message: `${ids.length} findings marked as ${status.replace('_', ' ')}`, type: 'success' })
      if (filters.status && filters.status !== status) {
        ids.forEach(id => removeFinding(id))
      }
      clearSelection()
    } catch (e) {
      onToast({ message: `Bulk action failed: ${e instanceof Error ? e.message : 'Unknown error'}`, type: 'error' })
    }
  }, [selected, updateFinding, onToast, filters.status, removeFinding, clearSelection])

  const bulkWhitelist = useCallback(async () => {
    const ids = Array.from(selected)
    try {
      await Promise.all(ids.map(id => {
        const f = findings.find(ff => ff.id === id)
        if (f?.domain) return addToWhitelist({ domain: f.domain, finding_id: f.id, entry_type: 'false_positive' })
        return Promise.resolve()
      }))
      onToast({ message: `${ids.length} domains whitelisted`, type: 'success' })
      ids.forEach(id => removeFinding(id))
      clearSelection()
    } catch (e) {
      onToast({ message: `Bulk whitelist failed: ${e instanceof Error ? e.message : 'Unknown error'}`, type: 'error' })
    }
  }, [selected, findings, onToast, removeFinding, clearSelection])

  const bulkDelete = useCallback(async () => {
    const ids = Array.from(selected)
    if (!confirm(`Delete ${ids.length} findings?`)) return
    try {
      await Promise.all(ids.map(id => deleteFinding(id)))
      onToast({ message: `${ids.length} findings deleted`, type: 'info' })
      clearSelection()
    } catch (e) {
      onToast({ message: `Bulk delete failed: ${e instanceof Error ? e.message : 'Unknown error'}`, type: 'error' })
    }
  }, [selected, deleteFinding, onToast, clearSelection])

  // Bulk create case from selected findings
  const bulkCreateCase = useCallback(async () => {
    const ids = Array.from(selected)
    if (ids.length === 0) return
    try {
      // Confirm all selected first if needed
      const toConfirm = ids.filter(id => {
        const f = findings.find(ff => ff.id === id)
        return f && f.status !== 'confirmed'
      })
      if (toConfirm.length > 0) {
        await Promise.all(toConfirm.map(id => updateFinding(id, { status: 'confirmed' })))
      }
      const firstFinding = findings.find(f => ids.includes(f.id))
      const caseName = firstFinding?.domain || `Case (${ids.length} findings)`
      const newCase = await onCaseCreated(caseName, ids)
      onToast({ message: `Case "${newCase.name}" created with ${ids.length} findings`, type: 'success' })
      refreshCases()
      clearSelection()
      refresh()
    } catch (e) {
      onToast({ message: `Failed: ${e instanceof Error ? e.message : 'Unknown error'}`, type: 'error' })
    }
  }, [selected, findings, updateFinding, onCaseCreated, onToast, refreshCases, clearSelection, refresh])

  const hasModal = !!confirmTarget || !!assignTarget || !!screenshot || showAddFinding

  // Keyboard shortcuts
  useKeyboard({
    'j': () => {
      setCursorIdx(i => {
        const next = Math.min(i + 1, findings.length - 1)
        setActiveId(findings[next]?.id ?? null)
        return next
      })
    },
    'k': () => {
      setCursorIdx(i => {
        const next = Math.max(i - 1, 0)
        setActiveId(findings[next]?.id ?? null)
        return next
      })
    },
    'ArrowDown': () => {
      setCursorIdx(i => {
        const next = Math.min(i + 1, findings.length - 1)
        setActiveId(findings[next]?.id ?? null)
        return next
      })
    },
    'ArrowUp': () => {
      setCursorIdx(i => {
        const next = Math.max(i - 1, 0)
        setActiveId(findings[next]?.id ?? null)
        return next
      })
    },
    'x': () => {
      const f = findings[cursorIdx]
      if (f) toggleSelect(f.id)
    },
    'r': () => {
      if (activeFinding) handleStatusChange(activeFinding.id, 'reviewed')
    },
    'c': () => {
      if (activeFinding && activeFinding.status !== 'confirmed') setConfirmTarget(activeFinding)
    },
    'a': () => {
      if (activeFinding && activeFinding.status === 'confirmed' && !activeFinding.case_id) {
        setAssignTarget(activeFinding)
      }
    },
    'w': () => {
      if (activeFinding) handleWhitelist(activeFinding)
    },
      'Escape': () => {
        // Only handle Escape if no modal is open in the entire app
        if (document.querySelector('.modal-overlay')) return
        
        if (screenshot) setScreenshot(null)
        else if (confirmTarget) setConfirmTarget(null)
        else if (assignTarget) setAssignTarget(null)
        else if (selected.size > 0) clearSelection()
      },
  }, !hasModal)

  // Sync URL when active finding changes
  useEffect(() => { onUrlChange(activeId) }, [activeId]) // eslint-disable-line

  // Scroll active finding into view
  useEffect(() => {
    const el = listRef.current?.querySelector('.finding-row.active')
    el?.scrollIntoView({ block: 'nearest' })
  }, [activeId])

  return (
    <div className={`split-pane ${activeId ? 'has-active' : ''} ${isCompact ? 'is-compact' : ''}`} style={{ height: '100%' }}>
      <div className="split-list" ref={splitListRef}>
        {/* Toolbar */}
        <div className="toolbar">
          <div className="toolbar-row">
            <input
              className="input input-sm"
              placeholder="Search findings..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              style={{ flex: 1 }}
            />
          </div>
          <div className="toolbar-row">
            <select
              className="select select-sm"
              style={{ flex: 1 }}
              value={filters.status}
              onChange={(e) => setFilters(f => ({ ...f, status: e.target.value }))}
            >
              <option value="">All Status{stats ? ` (${stats.total_findings})` : ''}</option>
              {(['new', 'reviewed', 'confirmed', 'false_positive', 'resolved'] as const).map(s => {
                const count = stats?.by_status[s]
                const label = { new: 'New', reviewed: 'Reviewed', confirmed: 'Confirmed', false_positive: 'False Positive', resolved: 'Resolved' }[s]
                return <option key={s} value={s}>{label}{count ? ` (${count})` : ''}</option>
              })}
            </select>
            <select
              className="select select-sm"
              style={{ flex: 1 }}
              value={filters.threatLevel}
              onChange={(e) => setFilters(f => ({ ...f, threatLevel: e.target.value }))}
            >
              <option value="">All Threats</option>
              {(['critical', 'high', 'medium', 'low'] as const).map(t => {
                const count = stats?.by_threat_level[t]
                const label = { critical: 'Critical', high: 'High', medium: 'Medium', low: 'Low' }[t]
                return <option key={t} value={t}>{label}{count ? ` (${count})` : ''}</option>
              })}
            </select>
          </div>
          <div className="toolbar-row">
            <select
              className="select select-sm"
              style={{ flex: 1 }}
              value={filters.source}
              onChange={(e) => setFilters(f => ({ ...f, source: e.target.value }))}
            >
              <option value="">All Sources</option>
              {([
                ['certificate_transparency', 'CT Logs'],
                ['domain_typosquatting', 'Typosquat'],
                ['google_search', 'Google'],
                ['brave_search', 'Brave Search'],
                ['urlscan', 'URLScan'],
                ['github', 'GitHub'],
                ['google_play', 'Play Store'],
                ['app_store', 'App Store'],
                ['telegram', 'Telegram'],
                ['manual', 'Manual'],
              ] as [string, string][]).map(([val, label]) => {
                const count = stats?.by_source[val]
                return <option key={val} value={val}>{label}{count ? ` (${count})` : ''}</option>
              })}
            </select>
            <button className="btn btn-xs btn-primary" style={{ flex: 1 }} onClick={() => setShowAddFinding(true)}>
              + Add Finding
            </button>
          </div>
        </div>

        {/* Bulk action bar */}
        {selected.size > 0 && (
          <div className="bulk-bar">
            <span>{selected.size} selected</span>
            <div className="toolbar-spacer" />
            <button className="btn btn-xs" onClick={() => bulkAction('reviewed')}>Dismiss</button>
            <button className="btn btn-xs" onClick={bulkWhitelist}>Whitelist</button>
            <button className="btn btn-xs" onClick={bulkCreateCase}>Create Case</button>
            <button className="btn btn-xs btn-danger" onClick={bulkDelete}>Delete</button>
            <button className="btn btn-xs" onClick={clearSelection}>Clear</button>
          </div>
        )}

        {/* Finding list */}
        <div className="finding-list" ref={listRef}>
          {loading && findings.length === 0 ? (
            <div className="loading-spinner"><div className="spinner" />Loading...</div>
          ) : findings.length === 0 ? (
            <div style={{ padding: 40, textAlign: 'center', color: 'var(--text-muted)' }}>
              No findings match your filters.
            </div>
          ) : (
            findings.map((f, i) => (
              <FindingRow
                key={f.id}
                finding={f}
                isActive={f.id === activeId}
                isCursor={i === cursorIdx}
                isSelected={selected.has(f.id)}
                onClick={() => { setActiveId(f.id); setCursorIdx(i) }}
                onToggleSelect={() => toggleSelect(f.id)}
              />
            ))
          )}
        </div>

        {/* Pagination */}
        <div className="pagination-centered" style={{ padding: '16px 0', borderTop: '1px solid var(--border)', display: 'flex', justifyContent: 'center', alignItems: 'center', gap: 16 }}>
          <button className="btn btn-sm btn-ghost" onClick={prevPage} disabled={offset === 0}>&larr; Previous</button>
          <span className="pagination-info" style={{ fontSize: 13, color: 'var(--text-muted)' }}>
            Page {pageNum} {hasMore ? '' : '(last)'}
          </span>
          <button className="btn btn-sm btn-ghost" onClick={nextPage} disabled={!hasMore}>Next &rarr;</button>
        </div>
      </div>

      {/* Detail panel */}
      <div className="split-resizer" onMouseDown={handleMouseDown} />
      <div className="split-detail" style={{ position: 'relative' }}>
        {activeFinding ? (
          <FindingDetail
            finding={activeFinding}
            onStatusChange={(status) => handleStatusChange(activeFinding.id, status)}
            onConfirm={() => setConfirmTarget(activeFinding)}
            onAssignToCase={() => setAssignTarget(activeFinding)}
            onWhitelist={() => handleWhitelist(activeFinding)}
            onDelete={() => handleDelete(activeFinding)}
            onUpdated={() => refresh()}
            onScreenshot={setScreenshot}
            onToast={onToast}
            onClose={isCompact ? () => setActiveId(null) : undefined}
          />
        ) : (
          <div className="finding-detail-empty">
            {findings.length > 0
              ? 'Select a finding to review'
              : 'No findings to display'}
          </div>
        )}
      </div>

      {/* Confirm dialog: confirm finding + assign to case */}
      {confirmTarget && (
        <ConfirmDialog
          finding={confirmTarget}
          cases={cases}
          onConfirm={handleConfirmSubmit}
          onClose={() => setConfirmTarget(null)}
        />
      )}

      {/* Assign dialog: assign already-confirmed finding to case */}
      {assignTarget && (
        <ConfirmDialog
          finding={assignTarget}
          cases={cases}
          assignOnly
          onConfirm={handleAssignSubmit}
          onClose={() => setAssignTarget(null)}
        />
      )}

      {screenshot && (
        <ScreenshotViewer src={screenshot} onClose={() => setScreenshot(null)} />
      )}

      {/* Add Finding Modal */}
      {showAddFinding && (
        <Modal
          title="Add Finding Manually"
          onClose={() => { setShowAddFinding(false); setAddUrl(''); setAddComment('') }}
          footer={
            <>
              <button className="btn" onClick={() => { setShowAddFinding(false); setAddUrl(''); setAddComment('') }}>Cancel</button>
              <button
                className="btn btn-primary"
                disabled={adding || !addUrl.trim()}
                onClick={async () => {
                  setAdding(true)
                  try {
                    await createManualFinding(addUrl.trim(), addComment.trim() || undefined)
                    onToast({ message: 'Finding added, evaluation started', type: 'success' })
                    setShowAddFinding(false)
                    setAddUrl('')
                    setAddComment('')
                    refresh()
                  } catch (e) {
                    onToast({ message: `Failed: ${e instanceof Error ? e.message : 'error'}`, type: 'error' })
                  } finally {
                    setAdding(false)
                  }
                }}
              >
                {adding ? 'Adding...' : 'Add & Evaluate'}
              </button>
            </>
          }
        >
          <div className="field-group">
            <div className="field-label">Website URL</div>
            <input
              className="input"
              style={{ width: '100%' }}
              value={addUrl}
              onChange={(e) => setAddUrl(e.target.value)}
              placeholder="https://suspicious-site.com"
              autoFocus
              onKeyDown={(e) => { if (e.key === 'Enter' && addUrl.trim()) e.currentTarget.form?.requestSubmit() }}
            />
          </div>
          <div className="field-group">
            <div className="field-label">Comment (optional)</div>
            <textarea
              className="textarea"
              style={{ width: '100%' }}
              rows={2}
              value={addComment}
              onChange={(e) => setAddComment(e.target.value)}
              placeholder="Why is this suspicious?"
            />
          </div>
        </Modal>
      )}
    </div>
  )
}
