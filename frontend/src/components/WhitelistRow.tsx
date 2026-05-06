import type { WhitelistEntry } from '../types'

interface Props {
  entry: WhitelistEntry
  isActive: boolean
  isCursor: boolean
  onClick: () => void
}

export default function WhitelistRow({ entry, isActive, isCursor, onClick }: Props) {
  return (
    <div 
      className={`finding-row ${isActive ? 'active' : ''} ${isCursor ? 'cursor' : ''}`}
      onClick={onClick}
    >
      <div className="finding-row-main">
        <div className="finding-row-domain" style={{ fontFamily: 'var(--font-mono)' }}>
          {entry.value}
        </div>
        <div className="finding-row-subtitle">
          <span className="badge badge-source" style={{ textTransform: 'uppercase', fontSize: '9px', padding: '1px 5px' }}>{entry.type || 'domain'}</span>
          <span className="finding-row-sep">&middot;</span>
          <span>Added: {entry.added_at ? new Date(entry.added_at + (entry.added_at.includes('Z') ? '' : 'Z')).toLocaleDateString() : '—'}</span>
        </div>
      </div>
    </div>
  )
}
