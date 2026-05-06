import type { Finding, CaseSummary, StatsResponse, EvaluationRun, MetadataVersion, WhitelistEntry, ScanRun, ComplaintDraft, ComplaintTemplate, FindingComplaint, LegalEntity } from '../types'

const BASE = '/api'

let currentApiKey = localStorage.getItem('brand_looker_api_key') || (import.meta.env.VITE_API_KEY as string | undefined)

export function setClientApiKey(key: string | null) {
  currentApiKey = key || undefined
  if (key) {
    localStorage.setItem('brand_looker_api_key', key)
  } else {
    localStorage.removeItem('brand_looker_api_key')
  }
}

export function getClientApiKey() {
  return currentApiKey
}

let onUnauthorized: (() => void) | null = null

export function setUnauthorizedHandler(handler: () => void) {
  onUnauthorized = handler
}

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    headers: {
      'Content-Type': 'application/json',
      ...(currentApiKey ? { 'X-API-Key': currentApiKey } : {}),
      ...options?.headers,
    },
    ...options,
  })
  const contentType = res.headers.get('content-type') || ''
  const isJson = contentType.includes('application/json')

  if (!res.ok) {
    if (res.status === 401) {
      onUnauthorized?.()
      throw new Error('Unauthorized')
    }
    if (isJson) {
      const err = await res.json().catch(() => ({ detail: res.statusText }))
      throw new Error(err.detail || `Request failed: ${res.status}`)
    }
    const text = await res.text().catch(() => '')
    throw new Error(text || `Request failed: ${res.status}`)
  }

  if (res.status === 204) return undefined as T
  if (isJson) return res.json() as Promise<T>
  return (await res.text()) as T
}

// Findings
export async function listFindings(params: {
  status?: string
  source?: string
  threat_level?: string
  entry_status?: string
  case_id?: number
  q?: string
  limit?: number
  offset?: number
}): Promise<Finding[]> {
  const q = new URLSearchParams()
  if (params.status) q.set('status', params.status)
  if (params.source) q.set('source', params.source)
  if (params.threat_level) q.set('threat_level', params.threat_level)
  if (params.entry_status) q.set('entry_status', params.entry_status)
  if (params.case_id != null) q.set('case_id', String(params.case_id))
  if (params.q) q.set('q', params.q)
  q.set('limit', String(params.limit ?? 100))
  q.set('offset', String(params.offset ?? 0))
  return request<Finding[]>(`/findings?${q}`)
}

export async function getFinding(id: number): Promise<Finding> {
  return request<Finding>(`/findings/${id}`)
}

export async function createManualFinding(url: string, comment?: string): Promise<Finding> {
  return request<Finding>('/findings', {
    method: 'POST',
    body: JSON.stringify({ url, comment: comment || undefined }),
  })
}

export async function updateFinding(id: number, data: Partial<{
  status: string
  threat_level: string
  entry_status: string
  escalation_status: string
  case_id: number | null
  target_urls: (string | Record<string, unknown>)[]
  whois_data: string
  domain_registrar: string
  hosting_provider: string
  entry_comment: string
}>): Promise<Finding> {
  return request<Finding>(`/findings/${id}`, {
    method: 'PATCH',
    body: JSON.stringify(data),
  })
}

export async function deleteFinding(id: number): Promise<void> {
  await request(`/findings/${id}`, { method: 'DELETE' })
}

// Finding Complaints history
export async function listFindingComplaints(findingId: number): Promise<FindingComplaint[]> {
  return request<FindingComplaint[]>(`/findings/${findingId}/complaints`)
}

// Cases
export async function listCases(includeEntries = false): Promise<CaseSummary[]> {
  return request<CaseSummary[]>(`/cases?include_entries=${includeEntries}`)
}

export async function getCase(id: number): Promise<CaseSummary> {
  return request<CaseSummary>(`/cases/${id}`)
}

export async function createCase(data: {
  name?: string
  comment?: string
  finding_ids?: number[]
}): Promise<CaseSummary> {
  return request<CaseSummary>('/cases', {
    method: 'POST',
    body: JSON.stringify(data),
  })
}

export async function updateCase(id: number, data: {
  name?: string
  comment?: string
}): Promise<CaseSummary> {
  return request<CaseSummary>(`/cases/${id}`, {
    method: 'PATCH',
    body: JSON.stringify(data),
  })
}

export async function deleteCase(id: number): Promise<void> {
  await request(`/cases/${id}`, { method: 'DELETE' })
}

export async function attachFindings(caseId: number, findingIds: number[]): Promise<void> {
  await request(`/cases/${caseId}/attach`, {
    method: 'POST',
    body: JSON.stringify({ finding_ids: findingIds }),
  })
}

export async function detachFindings(caseId: number, findingIds?: number[]): Promise<void> {
  await request(`/cases/${caseId}/detach`, {
    method: 'POST',
    body: JSON.stringify({ finding_ids: findingIds ?? null }),
  })
}

export async function mergeCases(data: {
  source_case_ids: number[]
  target_case_id?: number
  target_name?: string
  target_comment?: string
}): Promise<CaseSummary> {
  return request<CaseSummary>('/cases/merge', {
    method: 'POST',
    body: JSON.stringify(data),
  })
}

// Stats
export async function getStats(): Promise<StatsResponse> {
  return request<StatsResponse>('/stats')
}

// Classification & Evaluation
export async function classifyFinding(findingId: number): Promise<Finding> {
  return request<Finding>(`/findings/${findingId}/classify`, { method: 'POST' })
}

export async function evaluateFinding(findingId: number): Promise<{ status: string; summary: Record<string, number> }> {
  return request(`/findings/${findingId}/evaluate`, { method: 'POST' })
}

// Evaluations
export async function listEvaluations(findingId: number): Promise<EvaluationRun[]> {
  return request<EvaluationRun[]>(`/findings/${findingId}/target-evaluations`)
}

export async function listMetadataHistory(findingId: number): Promise<MetadataVersion[]> {
  return request<MetadataVersion[]>(`/findings/${findingId}/target-metadata-history`)
}

export async function updateTargetMetadata(findingId: number, metadataId: number, data: { registrar_contacts?: any[], hosting_contacts?: any[] }): Promise<MetadataVersion> {
  return request<MetadataVersion>(`/findings/${findingId}/target-metadata/${metadataId}`, {
    method: 'PATCH',
    body: JSON.stringify(data),
  })
}

export async function runEvaluations(findingIds?: number[]): Promise<void> {
  await request('/target-evaluations/run', {
    method: 'POST',
    body: JSON.stringify({ finding_ids: findingIds ?? null }),
  })
}

export function screenshotUrl(findingId: number, runId: number): string {
  const keyQuery = currentApiKey ? `?api_key=${encodeURIComponent(currentApiKey)}` : ''
  return `${BASE}/findings/${findingId}/target-screenshots/${runId}${keyQuery}`
}

// Whitelist
export async function listWhitelist(): Promise<WhitelistEntry[]> {
  return request<WhitelistEntry[]>('/whitelist')
}

export async function addToWhitelist(data: {
  domain: string
  finding_id?: number
  reason?: string
  entry_type?: string
}): Promise<void> {
  await request('/whitelist', {
    method: 'POST',
    body: JSON.stringify(data),
  })
}

export async function removeFromWhitelist(id: number): Promise<void> {
  await request(`/whitelist/${id}`, { method: 'DELETE' })
}

// Scan
export async function triggerScan(collector = 'all'): Promise<unknown> {
  return request(`/scan?collector=${collector}`, { method: 'POST' })
}

export async function stopScan(): Promise<unknown> {
  return request('/scan/stop', { method: 'POST' })
}

export async function listScanRuns(): Promise<ScanRun[]> {
  return request<ScanRun[]>('/scan-runs')
}

// Config
export async function getConfig(): Promise<Record<string, unknown>> {
  return request('/config')
}

export async function getScanStatus(): Promise<{ 
  status: 'idle' | 'running'; 
  last_run: string | null;
  last_total?: number;
  last_new?: number;
  error?: string;
}> {
  return request('/scan/status')
}

// Complaints
export async function previewComplaint(findingIds: number[], caseId?: number, templateId?: number): Promise<ComplaintDraft> {
  return request<ComplaintDraft>('/complaints/preview', {
    method: 'POST',
    body: JSON.stringify({ finding_ids: findingIds, case_id: caseId, template_id: templateId }),
  })
}

export async function createComplaintDraft(findingIds: number[], caseId?: number, templateId?: number, data?: Partial<ComplaintDraft>): Promise<ComplaintDraft> {
  return request<ComplaintDraft>('/complaints/draft', {
    method: 'POST',
    body: JSON.stringify({ 
      finding_ids: findingIds, 
      case_id: caseId, 
      template_id: templateId,
      ...data
    }),
  })
}

export async function getComplaint(id: number): Promise<ComplaintDraft> {
  return request<ComplaintDraft>(`/complaints/${id}`)
}

export async function updateComplaint(id: number, data: Partial<ComplaintDraft>): Promise<ComplaintDraft> {
  return request<ComplaintDraft>(`/complaints/${id}`, {
    method: 'PATCH',
    body: JSON.stringify(data),
  })
}

export async function sendComplaint(id: number): Promise<{ message: string }> {
  return request<{ message: string }>(`/complaints/${id}/send`, { method: 'POST' })
}

// Templates
export async function listTemplates(recipientType?: string): Promise<ComplaintTemplate[]> {
  const q = recipientType ? `?recipient_type=${encodeURIComponent(recipientType)}` : ''
  return request<ComplaintTemplate[]>(`/templates${q}`)
}

export async function suggestTemplate(source: string): Promise<{ suggested_recipient_type: string; template: ComplaintTemplate | null }> {
  return request(`/templates/suggest?source=${encodeURIComponent(source)}`)
}

export async function createTemplate(data: Omit<ComplaintTemplate, 'id'>): Promise<ComplaintTemplate> {
  return request<ComplaintTemplate>('/templates', {
    method: 'POST',
    body: JSON.stringify(data),
  })
}

export async function updateTemplate(id: number, data: Partial<ComplaintTemplate>): Promise<ComplaintTemplate> {
  return request<ComplaintTemplate>(`/templates/${id}`, {
    method: 'PUT',
    body: JSON.stringify(data),
  })
}

export async function deleteTemplate(id: number): Promise<void> {
  await request(`/templates/${id}`, { method: 'DELETE' })
}

export async function migrateTemplatePlaceholders(apply = true): Promise<{
  status: string
  apply: boolean
  total: number
  changed: number
  details: Array<{ id: number; name: string; recipient_type: string; added_placeholders: string[] }>
}> {
  return request(`/templates/migrate-placeholders?apply=${apply ? 'true' : 'false'}`, {
    method: 'POST',
  })
}

// Legal Entities
export async function listLegalEntities(entityType?: string): Promise<LegalEntity[]> {
  const q = entityType ? `?entity_type=${encodeURIComponent(entityType)}` : ''
  return request<LegalEntity[]>(`/legal-entities${q}`)
}

export async function deleteComplaint(id: number): Promise<void> {
  await request(`/complaints/${id}`, { method: 'DELETE' })
}
