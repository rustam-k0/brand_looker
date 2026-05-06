import { useState } from 'react'
import type { Finding, CaseSummary } from '../types'
import Modal from './Modal'

interface Props {
  finding: Finding
  cases: CaseSummary[]
  /** If true, the finding is already confirmed -- this is just case assignment */
  assignOnly?: boolean
  onConfirm: (mode: 'new' | 'existing', caseId?: number, caseName?: string) => void
  onClose: () => void
}

export default function ConfirmDialog({ finding, cases, assignOnly, onConfirm, onClose }: Props) {
  const [mode, setMode] = useState<'new' | 'existing'>(cases.length > 0 ? 'existing' : 'new')
  const [caseName, setCaseName] = useState(finding.domain || finding.url || 'New Case')
  const [selectedCaseId, setSelectedCaseId] = useState<number | null>(cases.length > 0 ? cases[0].id : null)
  const [submitting, setSubmitting] = useState(false)
  const [caseSearch, setCaseSearch] = useState('')

  const filteredCases = cases.filter(c =>
    !caseSearch || c.name.toLowerCase().includes(caseSearch.toLowerCase())
  )

  const handleSubmit = async () => {
    setSubmitting(true)
    try {
      if (mode === 'new') {
        onConfirm('new', undefined, caseName)
      } else if (selectedCaseId) {
        onConfirm('existing', selectedCaseId)
      }
    } finally {
      setSubmitting(false)
    }
  }

  const title = assignOnly ? 'Assign to Case' : 'Confirm Finding'
  const submitLabel = assignOnly
    ? (mode === 'new' ? 'Create Case' : 'Attach to Case')
    : (mode === 'new' ? 'Confirm & Create Case' : 'Confirm & Attach')

  return (
    <Modal
      title={title}
      onClose={onClose}
      footer={
        <>
          <button className="btn" onClick={onClose}>Cancel</button>
          <button
            className="btn btn-primary"
            onClick={handleSubmit}
            disabled={submitting || (mode === 'existing' && !selectedCaseId)}
          >
            {submitting ? 'Working...' : submitLabel}
          </button>
        </>
      }
    >
      <p style={{ fontSize: 13, color: 'var(--text-secondary)', marginBottom: 16 }}>
        {assignOnly ? (
          <>Assign <strong>{finding.domain || finding.url || `#${finding.id}`}</strong> to a case:</>
        ) : (
          <>Confirming <strong>{finding.domain || finding.url || `#${finding.id}`}</strong> as a verified threat. Choose where to assign it:</>
        )}
      </p>

      <div className="confirm-tabs">
        <button
          className={`confirm-tab ${mode === 'new' ? 'active' : ''}`}
          onClick={() => setMode('new')}
        >
          New Case
        </button>
        <button
          className={`confirm-tab ${mode === 'existing' ? 'active' : ''}`}
          onClick={() => setMode('existing')}
        >
          Existing Case
        </button>
      </div>

      {mode === 'new' ? (
        <div className="field-group">
          <div className="field-label">Case Name</div>
          <input
            className="input"
            style={{ width: '100%' }}
            value={caseName}
            onChange={(e) => setCaseName(e.target.value)}
            autoFocus
            onKeyDown={(e) => { if (e.key === 'Enter') handleSubmit() }}
          />
        </div>
      ) : (
        <div>
          {cases.length > 5 && (
            <input
              className="input input-sm"
              style={{ width: '100%', marginBottom: 8 }}
              placeholder="Search cases..."
              value={caseSearch}
              onChange={(e) => setCaseSearch(e.target.value)}
              autoFocus
            />
          )}
          <div style={{ maxHeight: 240, overflowY: 'auto' }}>
            {filteredCases.length === 0 ? (
              <p style={{ color: 'var(--text-muted)', fontSize: 13 }}>
                {cases.length === 0 ? 'No cases yet. Create a new one.' : 'No cases match your search.'}
              </p>
            ) : (
              filteredCases.map(c => (
                <div
                  key={c.id}
                  className={`case-option ${selectedCaseId === c.id ? 'selected' : ''}`}
                  onClick={() => setSelectedCaseId(c.id)}
                >
                  <div className="case-option-name">{c.name}</div>
                  <div className="case-option-meta">
                    {c.active_entries} active, {c.resolved_entries} resolved
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      )}
    </Modal>
  )
}
