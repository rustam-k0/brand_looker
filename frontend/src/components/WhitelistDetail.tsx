import type { WhitelistEntry } from '../types'

interface Props {
  entry: WhitelistEntry
  onRemove: () => void
  removing: boolean
  onClose?: () => void
}

export default function WhitelistDetail({ entry, onRemove, removing, onClose }: Props) {
  const formatDate = (iso: string) => {
    if (!iso) return '—'
    return new Date(iso + (iso.includes('Z') ? '' : 'Z')).toLocaleString()
  }

  return (
    <div className="finding-detail whitelist-detail">
      {onClose && (
        <div className="mobile-back-btn" onClick={onClose} style={{ margin: '-24px -24px 24px -24px', borderTopLeftRadius: '8px', borderTopRightRadius: '8px' }}>
          &larr; Back to Whitelist
        </div>
      )}
      <div className="detail-header">
        <h2 className="detail-domain" style={{ fontSize: '24px', letterSpacing: '-0.5px' }}>{entry.value}</h2>
        <div style={{ display: 'flex', gap: '8px', marginTop: '12px' }}>
          <span className={`recipient-badge recipient-${entry.type === 'custom_domain' ? 'domain' : (entry.type || 'domain')}`} style={{ fontSize: 12, padding: '4px 12px' }}>
            {entry.type === 'custom_domain' ? 'DOMAIN' : (entry.type || 'domain').toUpperCase()}
          </span>
        </div>
      </div>

      <div className="detail-section">
        <div className="detail-section-title">Record Information</div>
        <div className="detail-meta" style={{ gridTemplateColumns: '140px 1fr', gap: '12px 24px' }}>
          <span className="detail-meta-label">Pattern</span>
          <span className="detail-meta-value mono" style={{ color: 'var(--accent)' }}>{entry.pattern}</span>
          
          <span className="detail-meta-label">Added On</span>
          <span className="detail-meta-value">{formatDate(entry.added_at)}</span>
          
          <span className="detail-meta-label">Entry ID</span>
          <span className="detail-meta-value">#{entry.id}</span>
        </div>
      </div>

      <div className="detail-section">
        <div className="detail-section-title">Reason / Context</div>
        <div className="detail-description" style={{ 
          background: 'rgba(255,255,255,0.03)', 
          padding: '16px', 
          borderRadius: '8px',
          border: '1px solid var(--border-subtle)',
          minHeight: '80px'
        }}>
          {entry.reason || <em style={{ opacity: 0.5 }}>No reason or context provided for this whitelist entry.</em>}
        </div>
      </div>

      <div style={{ marginTop: '40px', paddingTop: '24px', borderTop: '1px solid var(--border)' }}>
        <button 
          className="btn btn-danger" 
          onClick={onRemove}
          disabled={removing}
          style={{ padding: '8px 20px' }}
        >
          {removing ? 'Removing...' : 'Remove from Whitelist'}
        </button>
        <p style={{ marginTop: '12px', fontSize: '12px', color: 'var(--text-muted)' }}>
          Note: Removing this domain will re-add it as a new finding in Triage for re-evaluation.
        </p>
      </div>
    </div>
  )
}
