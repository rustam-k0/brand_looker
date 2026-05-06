import type { CaseSummary } from '../types'

function timeAgo(iso: string): string {
  const diff = Date.now() - new Date(iso).getTime()
  const mins = Math.floor(diff / 60000)
  if (mins < 60) return `${mins}m ago`
  const hours = Math.floor(mins / 60)
  if (hours < 24) return `${hours}h ago`
  const days = Math.floor(hours / 24)
  return `${days}d ago`
}

interface Props {
  case_: CaseSummary
  isActive: boolean
  onClick: () => void
}

export default function CaseCard({ case_, isActive, onClick }: Props) {
  return (
    <div className={`case-card ${isActive ? 'active' : ''}`} onClick={onClick}>
      <div className="case-card-name">{case_.name}</div>
      <div className="case-card-meta">
        <span className="case-card-count">
          <span style={{ color: 'var(--danger)' }}>{case_.active_entries}</span> active
        </span>
        <span className="case-card-count">
          <span style={{ color: 'var(--success)' }}>{case_.resolved_entries}</span> resolved
        </span>
        <span style={{ marginLeft: 'auto' }}>{timeAgo(case_.updated_at)}</span>
      </div>
      {case_.comment && (
        <div className="case-card-comment">{case_.comment}</div>
      )}
    </div>
  )
}
