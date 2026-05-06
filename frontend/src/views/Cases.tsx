import { useState, useCallback, useEffect, useRef } from 'react'
import type { CaseSummary, Finding, Toast, View } from '../types'
import CaseCard from '../components/CaseCard'
import CaseDetail from '../components/CaseDetail'
import Modal from '../components/Modal'
import { updateFinding } from '../api/client'

interface Props {
  cases: CaseSummary[]
  initialCaseId?: number
  onCreateCase: (name?: string, comment?: string) => Promise<CaseSummary>
  onUpdateCase: (id: number, data: { name?: string; comment?: string }) => Promise<CaseSummary>
  onDeleteCase: (id: number) => Promise<void>
  onDetachFindings: (caseId: number, findingIds?: number[]) => Promise<void>
  onMergeCases: (sourceIds: number[], targetId?: number, targetName?: string) => Promise<CaseSummary>
  onNavigate: (view: View) => void
  onToast: (t: Omit<Toast, 'id'>) => void
  refreshCases: () => void
  loading: boolean
  onUrlChange: (caseId: number | null) => void
}

export default function Cases({
  cases, initialCaseId, onCreateCase, onUpdateCase, onDeleteCase,
  onDetachFindings, onMergeCases, onNavigate, onToast, refreshCases, loading, onUrlChange,
}: Props) {
  const [activeCaseId, setActiveCaseId] = useState<number | null>(initialCaseId ?? null)
  const [search, setSearch] = useState('')
  const [showCreate, setShowCreate] = useState(false)
  const [newCaseName, setNewCaseName] = useState('')
  const [newCaseComment, setNewCaseComment] = useState('')
  const [mergeSelection, setMergeSelection] = useState<Set<number>>(new Set())
  const [showMerge, setShowMerge] = useState(false)
  const [mergeName, setMergeName] = useState('')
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

  const filtered = cases.filter(c =>
    !search || c.name.toLowerCase().includes(search.toLowerCase()) ||
    (c.comment && c.comment.toLowerCase().includes(search.toLowerCase()))
  )

  const handleCreate = async () => {
    try {
      const created = await onCreateCase(newCaseName || undefined, newCaseComment || undefined)
      setShowCreate(false)
      setNewCaseName('')
      setNewCaseComment('')
      setActiveCaseId(created.id)
      refreshCases()
      onToast({ message: `Case "${created.name}" created`, type: 'success' })
    } catch {
      onToast({ message: 'Failed to create case', type: 'error' })
    }
  }

  const handleDeleteCase = useCallback(async (id: number) => {
    await onDeleteCase(id)
    if (activeCaseId === id) setActiveCaseId(null)
    refreshCases()
  }, [onDeleteCase, activeCaseId, refreshCases])

  const handleMerge = async () => {
    const ids = Array.from(mergeSelection)
    try {
      const merged = await onMergeCases(ids, undefined, mergeName || undefined)
      setShowMerge(false)
      setMergeSelection(new Set())
      setMergeName('')
      setActiveCaseId(merged.id)
      refreshCases()
      onToast({ message: `${ids.length} cases merged`, type: 'success' })
    } catch {
      onToast({ message: 'Merge failed', type: 'error' })
    }
  }

  const toggleMergeSelect = (id: number) => {
    setMergeSelection(prev => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  const handleUpdateFinding = useCallback(async (id: number, data: Record<string, unknown>) => {
    const updated = await updateFinding(id, data)
    return updated
  }, [])

  // Sync URL when active case changes
  useEffect(() => { onUrlChange(activeCaseId) }, [activeCaseId]) // eslint-disable-line

  useEffect(() => {
    if (initialCaseId !== undefined) {
      setActiveCaseId(initialCaseId)
    }
  }, [initialCaseId])

  return (
    <div className={`split-pane ${activeCaseId ? 'has-active' : ''}`} style={{ height: '100%' }}>
      <div className="split-list" ref={splitListRef}>
        <div className="toolbar">
          <input
            className="input input-sm"
            placeholder="Search cases..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            style={{ flex: 1 }}
          />
          <button className="btn btn-sm btn-primary" onClick={() => setShowCreate(true)}>
            New Case
          </button>
          {mergeSelection.size >= 2 && (
            <button className="btn btn-sm btn-warning" onClick={() => setShowMerge(true)}>
              Merge ({mergeSelection.size})
            </button>
          )}
        </div>

        <div className="case-list">
          {loading ? (
            <div className="loading-spinner"><div className="spinner" />Loading...</div>
          ) : filtered.length === 0 ? (
            <div style={{ padding: 40, textAlign: 'center', color: 'var(--text-muted)' }}>
              {cases.length === 0 ? 'No cases yet.' : 'No cases match your search.'}
            </div>
          ) : (
            filtered.map(c => (
              <div key={c.id} style={{ display: 'flex', alignItems: 'center' }}>
                <div style={{ padding: '0 0 0 12px' }}>
                  <input
                    type="checkbox"
                    checked={mergeSelection.has(c.id)}
                    onChange={() => toggleMergeSelect(c.id)}
                    title="Select for merge"
                    style={{ accentColor: 'var(--accent)' }}
                  />
                </div>
                <div style={{ flex: 1 }}>
                  <CaseCard
                    case_={c}
                    isActive={c.id === activeCaseId}
                    onClick={() => setActiveCaseId(c.id)}
                  />
                </div>
              </div>
            ))
          )}
        </div>
      </div>

      <div className="split-resizer" onMouseDown={handleMouseDown} />

      <div className="split-detail" style={{ position: 'relative' }}>
        {activeCaseId ? (
          <CaseDetail
            key={activeCaseId}
            caseId={activeCaseId}
            onUpdateCase={onUpdateCase}
            onDeleteCase={handleDeleteCase}
            onDetachFinding={onDetachFindings}
            onUpdateFinding={handleUpdateFinding}
            onNavigate={onNavigate}
            onToast={onToast}
            onClose={() => setActiveCaseId(null)}
          />
        ) : (
          <div className="case-detail-empty">Select a case to view details</div>
        )}
      </div>

      {/* Create Case Modal */}
      {showCreate && (
        <Modal
          title="Create Case"
          onClose={() => setShowCreate(false)}
          footer={
            <>
              <button className="btn" onClick={() => setShowCreate(false)}>Cancel</button>
              <button className="btn btn-primary" onClick={handleCreate}>Create</button>
            </>
          }
        >
          <div className="field-group">
            <div className="field-label">Case Name</div>
            <input
              className="input"
              style={{ width: '100%' }}
              value={newCaseName}
              onChange={(e) => setNewCaseName(e.target.value)}
              placeholder="e.g., Phishing campaign on example.com"
              autoFocus
              onKeyDown={(e) => { if (e.key === 'Enter') handleCreate() }}
            />
          </div>
          <div className="field-group">
            <div className="field-label">Comment (optional)</div>
            <textarea
              className="textarea"
              style={{ width: '100%' }}
              rows={3}
              value={newCaseComment}
              onChange={(e) => setNewCaseComment(e.target.value)}
              placeholder="Additional context..."
            />
          </div>
        </Modal>
      )}

      {/* Merge Cases Modal */}
      {showMerge && (
        <Modal
          title={`Merge ${mergeSelection.size} Cases`}
          onClose={() => setShowMerge(false)}
          footer={
            <>
              <button className="btn" onClick={() => setShowMerge(false)}>Cancel</button>
              <button className="btn btn-primary" onClick={handleMerge}>Merge</button>
            </>
          }
        >
          <p style={{ fontSize: 13, color: 'var(--text-secondary)', marginBottom: 16 }}>
            All findings from the selected cases will be merged into a new case.
            The original cases will be deleted.
          </p>
          <div className="field-group">
            <div className="field-label">New Case Name</div>
            <input
              className="input"
              style={{ width: '100%' }}
              value={mergeName}
              onChange={(e) => setMergeName(e.target.value)}
              placeholder="Merged Case"
              autoFocus
            />
          </div>
          <div style={{ fontSize: 12, color: 'var(--text-muted)', marginTop: 8 }}>
            Cases to merge: {Array.from(mergeSelection).map(id => {
              const c = cases.find(cs => cs.id === id)
              return c?.name || `#${id}`
            }).join(', ')}
          </div>
        </Modal>
      )}
    </div>
  )
}
