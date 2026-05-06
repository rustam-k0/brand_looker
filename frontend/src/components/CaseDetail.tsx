import { useState, useEffect, useCallback, useRef } from 'react'
import type { CaseSummary, Finding, Toast, View } from '../types'
import { ThreatDot, StatusBadge, EntryStatusBadge, SourceBadge } from './Badge'
import FindingDetail from './FindingDetail'
import ScreenshotViewer from './ScreenshotViewer'
import { getCase, getFinding, updateFinding as apiUpdateFinding } from '../api/client'

interface Props {
  caseId: number
  onUpdateCase: (id: number, data: { name?: string; comment?: string }) => Promise<CaseSummary>
  onDeleteCase: (id: number) => Promise<void>
  onDetachFinding: (caseId: number, findingIds: number[]) => Promise<void>
  onUpdateFinding: (id: number, data: Record<string, unknown>) => Promise<Finding>
  onNavigate: (view: View) => void
  onToast: (t: Omit<Toast, 'id'>) => void
  onClose?: () => void
}

export default function CaseDetail({
  caseId, onUpdateCase, onDeleteCase, onDetachFinding, onUpdateFinding, onNavigate, onToast, onClose,
}: Props) {
  const [caseData, setCaseData] = useState<CaseSummary | null>(null)
  const [loading, setLoading] = useState(true)
  const [entryFilter, setEntryFilter] = useState<'all' | 'active' | 'resolved'>('all')
  const [expandedFindingId, setExpandedFindingId] = useState<number | null>(null)
  const nameRef = useRef<HTMLInputElement>(null)
  const commentRef = useRef<HTMLTextAreaElement>(null)
  const nameEdited = useRef(false)

  const fetchCase = useCallback(async () => {
    setLoading(true)
    try {
      const data = await getCase(caseId)
      setCaseData(data)
    } catch {
      onToast({ message: 'Failed to load case', type: 'error' })
    } finally {
      setLoading(false)
    }
  }, [caseId, onToast])

  useEffect(() => { fetchCase() }, [fetchCase])

  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && expandedFindingId) {
        setExpandedFindingId(null)
      }
    }
    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [expandedFindingId])

  // Auto-save name on blur
  const saveName = useCallback(async (value: string) => {
    if (!value.trim() || !caseData) return
    if (value === caseData.name) return
    try {
      await onUpdateCase(caseId, { name: value })
      setCaseData(prev => prev ? { ...prev, name: value } : prev)
    } catch {
      onToast({ message: 'Failed to save name', type: 'error' })
    }
  }, [caseId, caseData, onUpdateCase, onToast])

  // Auto-save comment on blur
  const saveComment = useCallback(async (value: string) => {
    if (!caseData) return
    if (value === (caseData.comment || '')) return
    try {
      await onUpdateCase(caseId, { comment: value || undefined })
      setCaseData(prev => prev ? { ...prev, comment: value || null } : prev)
    } catch {
      onToast({ message: 'Failed to save comment', type: 'error' })
    }
  }, [caseId, caseData, onUpdateCase, onToast])

  const handleDetach = async (findingId: number) => {
    try {
      await onDetachFinding(caseId, [findingId])
      if (expandedFindingId === findingId) setExpandedFindingId(null)
      await fetchCase()
      onToast({ message: 'Finding detached', type: 'info' })
    } catch {
      onToast({ message: 'Failed to detach', type: 'error' })
    }
  }

  const handleEntryStatusToggle = async (finding: Finding) => {
    const newStatus = finding.entry_status === 'active' ? 'resolved' : 'active'
    try {
      await onUpdateFinding(finding.id, { entry_status: newStatus })
      await fetchCase()
    } catch {
      onToast({ message: 'Failed to update', type: 'error' })
    }
  }

  const handleDelete = async () => {
    if (!confirm('Delete this case? Findings will be detached but not deleted.')) return
    try {
      await onDeleteCase(caseId)
      onToast({ message: 'Case deleted', type: 'info' })
    } catch {
      onToast({ message: 'Failed to delete', type: 'error' })
    }
  }

  if (loading || !caseData) {
    return loading
      ? <div className="loading-spinner"><div className="spinner" />Loading case...</div>
      : <div className="case-detail-empty">Case not found</div>
  }

  const entries = (caseData.entries || []).filter(f => {
    if (entryFilter === 'active') return f.entry_status === 'active'
    if (entryFilter === 'resolved') return f.entry_status === 'resolved'
    return true
  })

  // Auto-generated name from domains
  const autoName = [...new Set((caseData.entries || []).map(f => f.domain).filter(Boolean))].join(', ') || 'Untitled Case'

  return (
    <div className="case-detail" style={{ display: 'flex', gap: 0, height: '100%', flexDirection: window.innerWidth <= 768 ? 'column' : 'row' }}>
      {onClose && (
        <div className="mobile-back-btn" onClick={onClose}>
          &larr; Back to Cases
        </div>
      )}
      {/* Main case content */}
      <div style={{ flex: 1, overflow: 'auto', padding: 24 }}>
        <div className="case-header">
          <input
            ref={nameRef}
            className="case-name-input"
            defaultValue={caseData.name}
            placeholder={autoName}
            onBlur={(e) => {
              const val = e.target.value.trim()
              if (nameEdited.current) {
                saveName(val || autoName)
                nameEdited.current = false
              }
            }}
            onChange={() => { nameEdited.current = true }}
            onKeyDown={(e) => { if (e.key === 'Enter') (e.target as HTMLInputElement).blur() }}
          />

          <textarea
            ref={commentRef}
            className="textarea case-comment-input"
            defaultValue={caseData.comment || ''}
            placeholder="Add a comment..."
            rows={1}
            onBlur={(e) => saveComment(e.target.value.trim())}
            onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); (e.target as HTMLTextAreaElement).blur() } }}
          />

          <div className="case-stats">
            <span><span className="case-stat-value">{caseData.active_entries}</span> active</span>
            <span><span className="case-stat-value">{caseData.resolved_entries}</span> resolved</span>
            <span style={{ color: 'var(--text-muted)', fontSize: 12 }}>
              Created {new Date(caseData.created_at).toLocaleDateString()}
            </span>
            <div style={{ flex: 1 }} />
            <button className="btn btn-xs btn-danger" onClick={handleDelete}>Delete</button>
          </div>
        </div>

        <div className="case-entries-header">
          <div className="case-entries-tabs">
            {(['all', 'active', 'resolved'] as const).map(tab => (
              <button
                key={tab}
                className={`case-entry-tab ${entryFilter === tab ? 'active' : ''}`}
                onClick={() => setEntryFilter(tab)}
              >
                {tab === 'all' ? `All (${caseData.entry_count})` : tab === 'active' ? `Active (${caseData.active_entries})` : `Resolved (${caseData.resolved_entries})`}
              </button>
            ))}
          </div>
        </div>

        {entries.length === 0 ? (
          <div style={{ padding: 20, textAlign: 'center', color: 'var(--text-muted)' }}>
            No entries matching filter.
          </div>
        ) : (
          entries.map(f => (
            <div
              key={f.id}
              className={`case-entry ${expandedFindingId === f.id ? 'case-entry-expanded' : ''}`}
              onClick={() => setExpandedFindingId(expandedFindingId === f.id ? null : f.id)}
              style={{ cursor: 'pointer' }}
            >
              <ThreatDot level={f.threat_level} />
              <div className="case-entry-main">
                <div className="case-entry-domain">{f.domain || f.url || `Finding #${f.id}`}</div>
                <div className="case-entry-info">
                  <SourceBadge source={f.source} />
                  <EntryStatusBadge status={f.entry_status} />
                  {f.entry_comment && <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>{f.entry_comment.slice(0, 60)}</span>}
                </div>
              </div>
            </div>
          ))
        )}
      </div>

      {/* Expanded finding detail sidebar */}
      {expandedFindingId && (
        <FindingSidebar
          key={expandedFindingId}
          findingId={expandedFindingId}
          caseId={caseId}
          onClose={() => setExpandedFindingId(null)}
          onDetach={handleDetach}
          onEntryStatusToggle={handleEntryStatusToggle}
          onNavigate={onNavigate}
          onToast={onToast}
          onRefreshCase={fetchCase}
        />
      )}
    </div>
  )
}

function FindingSidebar({ findingId, caseId, onClose, onDetach, onEntryStatusToggle, onNavigate, onToast, onRefreshCase }: {
  findingId: number
  caseId: number
  onClose: () => void
  onDetach: (id: number) => void
  onEntryStatusToggle: (f: Finding) => void
  onNavigate: (v: View) => void
  onToast: (t: { message: string; type: 'success' | 'error' | 'info' }) => void
  onRefreshCase: () => void
}) {
  const [finding, setFinding] = useState<Finding | null>(null)
  const [screenshot, setScreenshot] = useState<string | null>(null)

  useEffect(() => {
    getFinding(findingId).then(setFinding).catch(() => setFinding(null))
  }, [findingId])

  return (
    <div className="case-finding-detail">
      <div style={{ padding: '8px 12px', borderBottom: '1px solid var(--border)', display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 6, flexShrink: 0 }}>
        {finding && (
          <div style={{ display: 'flex', gap: 4, flex: 1 }}>
            <button className="btn btn-xs" onClick={() => { onEntryStatusToggle(finding); onRefreshCase() }}>
              {finding.entry_status === 'active' ? 'Resolve' : 'Reopen'}
            </button>
            <button className="btn btn-xs btn-ghost" onClick={() => onNavigate({ page: 'triage', findingId })}>
              Triage
            </button>
            <button className="btn btn-xs btn-ghost" style={{ color: 'var(--danger)' }} onClick={() => onDetach(findingId)}>
              Detach
            </button>
          </div>
        )}
        <button className="btn btn-xs btn-ghost" onClick={onClose}>&times;</button>
      </div>
      <div style={{ overflow: 'auto', flex: 1 }}>
        {!finding ? (
          <div className="loading-spinner"><div className="spinner" />Loading...</div>
        ) : (
          <FindingDetail
            finding={finding}
            onStatusChange={async (status) => {
              await apiUpdateFinding(finding.id, { status })
              getFinding(findingId).then(setFinding)
              onRefreshCase()
            }}
            onConfirm={() => {}}
            onAssignToCase={() => {}}
            onWhitelist={() => {}}
            onDelete={() => {}}
            onUpdated={() => {
              getFinding(findingId).then(setFinding)
              onRefreshCase()
            }}
            onScreenshot={setScreenshot}
            onToast={onToast}
          />
        )}
      </div>
      {screenshot && <ScreenshotViewer src={screenshot} onClose={() => setScreenshot(null)} />}
    </div>
  )
}
