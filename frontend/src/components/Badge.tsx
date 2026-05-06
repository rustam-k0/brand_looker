const SOURCE_LABELS: Record<string, string> = {
  certificate_transparency: 'CT Logs',
  domain_typosquatting: 'Typosquat',
  google_search: 'Google',
  urlscan: 'URLScan',
  github: 'GitHub',
  google_play: 'Play Store',
  app_store: 'App Store',
  telegram: 'Telegram',
  manual: 'Manual',
}

export function ThreatBadge({ level }: { level: string }) {
  return <span className={`badge badge-threat-${level}`}>{level}</span>
}

export function StatusBadge({ status }: { status: string }) {
  const label = status === 'false_positive' ? 'Reviewed' : status
  return <span className={`badge badge-status-${status}`}>{label}</span>
}

export function SourceBadge({ source }: { source: string }) {
  return <span className="badge badge-source">{SOURCE_LABELS[source] || source}</span>
}

export function ThreatDot({ level }: { level: string }) {
  return <span className={`threat-dot threat-dot-${level}`} title={level} />
}

export function EntryStatusBadge({ status }: { status: string }) {
  const cls = status === 'active' ? 'badge-status-confirmed' : 'badge-status-resolved'
  return <span className={`badge ${cls}`}>{status}</span>
}
