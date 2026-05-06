import type { Finding } from '../types'

interface Props {
  finding: Finding
  onStatusChange: (status: string) => void
  onConfirm: () => void
  onAssignToCase: () => void
  onWhitelist: () => void
  onDelete: () => void
}

export default function FindingActions({ finding, onStatusChange, onConfirm, onAssignToCase, onWhitelist, onDelete }: Props) {
  const isConfirmed = finding.status === 'confirmed'
  const hasCase = finding.case_id != null

  return (
    <div className="detail-actions" style={{ gap: '6px', padding: '8px 24px', borderBottom: '1px solid var(--border-subtle)' }}>
      {finding.status === 'new' && (
        <button className="btn btn-sm" onClick={() => onStatusChange('reviewed')}>
          Dismiss <span className="kbd">r</span>
        </button>
      )}
      {!isConfirmed && (
        <button className="btn btn-sm btn-danger" onClick={onConfirm}>
          <span className="mobile-hide">Confirm Threat</span>
          <span className="mobile-show">Confirm</span>
          <span className="kbd">c</span>
        </button>
      )}
      {isConfirmed && !hasCase && (
        <button className="btn btn-sm btn-primary" onClick={onAssignToCase}>
          <span className="mobile-hide">Assign to Case</span>
          <span className="mobile-show">Assign</span>
          <span className="kbd">a</span>
        </button>
      )}
      {isConfirmed && hasCase && (
        <span style={{ display: 'inline-flex', alignItems: 'center', fontSize: 12, color: 'var(--text-muted)', gap: 4 }}>
          In case: <strong style={{ color: 'var(--text-secondary)' }}>{finding.case?.name}</strong>
        </span>
      )}
      <div className="detail-actions-divider" />
      {finding.domain && (
        <button className="btn btn-sm btn-ghost" onClick={onWhitelist}>
          <span className="mobile-hide">Whitelist</span>
          <span className="mobile-show">List</span>
          <span className="kbd">w</span>
        </button>
      )}
      <div className="detail-actions-spacer" />
      <button className="btn btn-sm btn-ghost" style={{ color: 'var(--danger)' }} onClick={onDelete}>
        Delete
      </button>
    </div>
  )
}
