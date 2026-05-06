export type ThreatLevel = 'low' | 'medium' | 'high' | 'critical'
export type FindingStatus = 'new' | 'reviewed' | 'confirmed' | 'false_positive' | 'resolved'
export type EntryStatus = 'active' | 'resolved'
export type RecipientType = 'registrar' | 'hosting' | 'platform' | 'direct' | 'custom'
export type Source =
  | 'certificate_transparency'
  | 'domain_typosquatting'
  | 'google_search'
  | 'brave_search'
  | 'urlscan'
  | 'github'
  | 'google_play'
  | 'app_store'
  | 'telegram'
  | 'manual'

export interface Finding {
  id: number
  domain: string | null
  url: string | null
  source: string
  source_id: string | null
  threat_level: string
  status: string
  entry_status: string
  escalation_status: string | null
  target_type: string | null
  title: string | null
  description: string | null
  matched_keyword: string | null
  target_urls: string[] | null
  target_url_items: TargetUrlItem[] | null
  whois_data: string | null
  domain_registrar: string | null
  hosting_provider: string | null
  entry_comment: string | null
  case_id: number | null
  discovered_at: string
  updated_at: string
  raw_data: Record<string, unknown> | null
  case: { id: number; name: string } | null
}

export interface TargetUrlItem {
  url: string
  source_page_url: string | null
  anchor_text: string | null
  dom_selector: string | null
  context_snippet: string | null
  method: string
}

export interface CaseSummary {
  id: number
  name: string
  comment: string | null
  created_at: string
  updated_at: string
  entry_count: number
  active_entries: number
  resolved_entries: number
  finding_ids: number[]
  entries?: Finding[]
}

export interface EvaluationRun {
  id: number
  finding_id: number
  target_url: string | null
  final_url: string | null
  is_available: boolean
  availability_reason: string | null
  http_status: number | null
  rendered_text_hash: string | null
  main_page_changed: boolean
  screenshot_path: string | null
  error_message: string | null
  created_at: string
}

export interface ContactInfo {
  name?: string
  role?: string
  email?: string
  phone?: string
  url?: string
  address?: string
}

export interface MetadataVersion {
  id: number
  finding_id: number
  whois_json: unknown
  domain_registrar: string | null
  hosting_provider: string | null
  resolved_ip: string | null
  asn: string | null
  as_org: string | null
  registrar_contacts: ContactInfo[]
  hosting_contacts: ContactInfo[]
  snapshot_hash: string
  valid_from: string
  valid_to: string | null
  is_current: boolean
}

export interface StatsResponse {
  total_findings: number
  by_status: Record<string, number>
  by_source: Record<string, number>
  by_threat_level: Record<string, number>
}

export interface WhitelistEntry {
  id: number
  type: string
  value: string
  pattern: string | null
  reason: string | null
  added_at: string
}

export interface ScanRun {
  id: number
  source: string
  status: string
  started_at: string
  completed_at: string | null
  findings_count: number
  new_findings_count: number
  error_message: string | null
}

export interface FindingFilters {
  status: string
  source: string
  threatLevel: string
  entryStatus: string
  q: string
}

export type View =
  | { page: 'dashboard' }
  | { page: 'triage'; findingId?: number; statusFilter?: string }
  | { page: 'cases'; caseId?: number }
  | { page: 'templates' }
  | { page: 'whitelist'; whitelistId?: number }

export interface Toast {
  id: string
  message: string
  type: 'success' | 'error' | 'info'
  action?: { label: string; onClick: () => void }
}

export interface ComplaintDraft {
  id: number
  status: string
  escalation_level: string
  recipient_email: string | null
  customized_subject: string | null
  customized_email_body: string | null
  customized_claim_text: string | null
  template_id?: number | null
  template_name?: string | null
  finding_ids?: number[]
  created_at?: string | null
  sent_at?: string | null
}

/** Summary of a complaint as shown in the history list (no body) */
export interface FindingComplaint {
  id: number
  status: string
  escalation_level: string
  recipient_email: string | null
  customized_subject: string | null
  template_id: number | null
  template_name: string | null
  created_at: string | null
  sent_at: string | null
}

export interface LegalEntity {
  id: number
  name: string
  entity_type: string
  email: string | null
  abuse_form_url: string | null
  comment: string | null
  created_at: string
  updated_at: string
}

export interface ComplaintTemplate {
  id: number
  name: string
  description: string | null
  recipient_type: RecipientType
  subject_template: string | null
  body_template: string | null
  claim_template: string | null
  cta_template: string | null
  /** Parsed JSON: { variable_name: "description" } */
  variables_schema: Record<string, string> | null
}
