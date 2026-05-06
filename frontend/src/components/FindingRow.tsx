import type { Finding } from '../types'
import { ThreatDot } from './Badge'

const SOURCE_LABELS: Record<string, string> = {
  certificate_transparency: 'CT Logs',
  domain_typosquatting: 'Typosquat',
  google_search: 'Google',
  brave_search: 'Brave',
  urlscan: 'URLScan',
  github: 'GitHub',
  google_play: 'Play Store',
  app_store: 'App Store',
  telegram: 'Telegram',
  manual: 'Manual',
}

function smartUrlLabel(finding: Finding): string {
  try {
    if (finding.url) {
      const u = new URL(finding.url)
      return u.hostname.replace(/^www\./, '')
    }
  } catch {}
  return finding.domain || ''
}

function parseUTC(iso: string): Date {
  if (!iso) return new Date()
  if (iso.includes('Z') || iso.includes('+') || (iso.split('T')[1] && iso.split('T')[1].includes('-'))) {
    return new Date(iso)
  }
  return new Date(iso + 'Z')
}

function timeAgo(iso: string): string {
  const diff = Date.now() - parseUTC(iso).getTime()
  const mins = Math.floor(diff / 60000)
  if (mins < 60) return `${mins}m`
  const hours = Math.floor(mins / 60)
  if (hours < 24) return `${hours}h`
  const days = Math.floor(hours / 24)
  if (days < 30) return `${days}d`
  return `${Math.floor(days / 30)}mo`
}

interface Props {
  finding: Finding
  isActive: boolean
  isCursor: boolean
  isSelected: boolean
  onClick: () => void
  onToggleSelect: (e: React.MouseEvent) => void
}

export default function FindingRow({ finding, isActive, isCursor, isSelected, onClick, onToggleSelect }: Props) {
  const classes = [
    'finding-row',
    isActive && 'active',
    isCursor && 'cursor',
  ].filter(Boolean).join(' ')

  const raw = finding.raw_data as any
  const preview = raw?.screenshot || raw?.icon || null

  return (
    <div 
      className={classes} 
      onClick={onClick}
    >
      {preview && (
        <div className="finding-row-preview">
          <img src={preview} alt="" />
        </div>
      )}
      <div className="finding-row-checkbox" onClick={(e) => { e.stopPropagation(); onToggleSelect(e) }}>
        <input type="checkbox" checked={isSelected} onChange={() => {}} />
      </div>
      <ThreatDot level={finding.threat_level} />
      <div className="finding-row-main">
        <div className="finding-row-domain">
          {finding.domain || smartUrlLabel(finding) || `Finding #${finding.id}`}
        </div>
        <div className="finding-row-subtitle">
          <span className="finding-row-source">{SOURCE_LABELS[finding.source] || finding.source}</span>
          {smartUrlLabel(finding) && finding.domain && smartUrlLabel(finding) !== finding.domain && (
            <>
              <span className="finding-row-sep">&middot;</span>
              <span style={{ color: 'var(--text-muted)', fontSize: '11px' }}>{smartUrlLabel(finding)}</span>
            </>
          )}
          {finding.case && (
            <>
              <span className="finding-row-sep">&middot;</span>
              <span className="finding-row-case">{finding.case.name}</span>
            </>
          )}
        </div>
      </div>
      <span className="finding-row-time">{timeAgo(finding.discovered_at)}</span>
    </div>
  )
}
