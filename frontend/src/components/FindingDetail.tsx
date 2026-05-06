import { useState, useEffect, useCallback, useMemo } from 'react'
import type { Finding, EvaluationRun, MetadataVersion, ContactInfo, FindingComplaint, RecipientType, ComplaintDraft, ComplaintTemplate } from '../types'
import { ThreatBadge, StatusBadge, SourceBadge, EntryStatusBadge } from './Badge'
import FindingActions from './FindingActions'
import { 
  listEvaluations, 
  listMetadataHistory, 
  screenshotUrl, 
  updateFinding, 
  classifyFinding, 
  evaluateFinding,
  listFindingComplaints,
  listTemplates,
  deleteComplaint,
  updateTargetMetadata,
  getComplaint
} from '../api/client'
import ComplaintWizard from './ComplaintWizard'

function parseUTC(iso: string): Date {
  if (!iso) return new Date()
  if (iso.includes('Z') || iso.includes('+') || (iso.split('T')[1] && iso.split('T')[1].includes('-'))) {
    return new Date(iso)
  }
  return new Date(iso + 'Z')
}

function formatDate(iso: string): string {
  return parseUTC(iso).toLocaleString()
}

function ContactRow({ contact, label }: { contact: ContactInfo; label: string }) {
  return (
    <div className="contact-row">
      <span className="contact-label">{label}{contact.role ? ` (${contact.role})` : ''}</span>
      {contact.name && <span className="contact-value">{contact.name}</span>}
      {contact.email && <span className="contact-value"><a href={`mailto:${contact.email}`}>{contact.email}</a></span>}
      {contact.phone && <span className="contact-value">{contact.phone}</span>}
      {contact.url && <span className="contact-value"><a href={contact.url} target="_blank" rel="noopener noreferrer">{contact.url}</a></span>}
      {contact.address && <span className="contact-value">{contact.address}</span>}
    </div>
  )
}

function InfoGroup({ title, contacts, whoisData }: { title: string; contacts?: ContactInfo[]; whoisData?: unknown }) {
  const [showRawWhois, setShowRawWhois] = useState(false)
  const hasContacts = contacts && contacts.length > 0
  const rawWhois = whoisData && typeof whoisData === 'object' && whoisData !== null
    ? (whoisData as Record<string, unknown>)._raw_whois as string | undefined
    : undefined

  return (
    <div className="info-group">
      <div className="info-group-title">{title}</div>
      {hasContacts && contacts.map((c, i) => (
        <ContactRow key={i} contact={c} label="" />
      ))}
      {rawWhois && (
        <>
          <button className="btn btn-xs btn-ghost" style={{ marginTop: 4 }} onClick={() => setShowRawWhois(!showRawWhois)}>
            {showRawWhois ? 'Hide' : 'Show'} raw WHOIS
          </button>
          {showRawWhois && <pre className="raw-data" style={{ marginTop: 4, maxHeight: 200 }}>{rawWhois}</pre>}
        </>
      )}
      {!hasContacts && !rawWhois && (
        <div style={{ fontSize: 12, color: 'var(--text-muted)', padding: '2px 0' }}>No contact details available</div>
      )}
    </div>
  )
}

function getPreviewImage(finding: Finding): string | null {
  const raw = finding.raw_data
  if (!raw) return null
  if (typeof raw.screenshot === 'string' && raw.screenshot) return raw.screenshot
  if (typeof raw.icon === 'string' && raw.icon) return raw.icon
  return null
}

interface Props {
  finding: Finding
  onStatusChange: (status: string) => Promise<void>
  onConfirm: () => void
  onAssignToCase: () => void
  onWhitelist: () => void
  onDelete: () => void
  onUpdated: (f: Finding) => void
  onScreenshot: (src: string) => void
  onToast: (t: { message: string; type: 'success' | 'error' | 'info' }) => void
  onClose?: () => void
}

type TabType = 'overview' | 'drafts' | 'history' | 'metadata'

export default function FindingDetail({
  finding, onStatusChange, onConfirm, onAssignToCase, onWhitelist, onDelete, onUpdated, onScreenshot, onToast, onClose,
}: Props) {
  const [activeTab, setActiveTab] = useState<TabType>('overview')
  const [evaluations, setEvaluations] = useState<EvaluationRun[]>([])
  const [metadataHistory, setMetadataHistory] = useState<MetadataVersion[]>([])
  const [complaints, setComplaints] = useState<FindingComplaint[]>([])
  const [loading, setLoading] = useState(false)
  const [templates, setTemplates] = useState<ComplaintTemplate[]>([])
  const [classifying, setClassifying] = useState(false)
  const [evaluating, setEvaluating] = useState(false)
  const [saving, setSaving] = useState(false)
  const [showComplaintWizard, setShowComplaintWizard] = useState(false)
  const [prefilledRecipientEmail, setPrefilledRecipientEmail] = useState<string | undefined>(undefined)
  const [prefilledTemplateId, setPrefilledTemplateId] = useState<number | undefined>(undefined)
  const [editingDraft, setEditingDraft] = useState<ComplaintDraft | null>(null)
  const [contacts, setContacts] = useState<{id: string, type: string, email: string}[]>([])
  const [draftRecipient, setDraftRecipient] = useState('')
  const [draftTemplate, setDraftTemplate] = useState<number | ''>('')

  const [editorState, setEditorState] = useState({
    domain_registrar: '',
    hosting_provider: '',
    entry_comment: '',
    entry_status: '',
    threat_level: '',
    escalation_status: '',
  })

  useEffect(() => {
    setEditorState({
      domain_registrar: finding.domain_registrar || '',
      hosting_provider: finding.hosting_provider || '',
      entry_comment: finding.entry_comment || '',
      entry_status: finding.entry_status || 'active',
      threat_level: finding.threat_level || 'medium',
      escalation_status: finding.escalation_status || 'none',
    })
  }, [finding])

  const fetchData = useCallback(async () => {
    setLoading(true)
    try {
      const [evals, meta, comps, ts] = await Promise.all([
        listEvaluations(finding.id).catch(() => []),
        listMetadataHistory(finding.id).catch(() => []),
        listFindingComplaints(finding.id).catch(() => []),
        listTemplates().catch(() => []),
      ])
      setEvaluations(evals)
      setMetadataHistory(meta)
      setComplaints(comps)
      setTemplates(ts)
    } finally {
      setLoading(false)
    }
  }, [finding.id])

  useEffect(() => {
    fetchData()
  }, [fetchData])

  const saveMetadata = async () => {
    setSaving(true)
    try {
      const updated = await updateFinding(finding.id, editorState)
      onUpdated(updated)
      onToast({ message: 'Metadata saved successfully', type: 'success' })
    } catch (e: any) {
      onToast({ message: `Failed to save metadata: ${e.message}`, type: 'error' })
    } finally {
      setSaving(false)
    }
  }

  const handleSaveContacts = async () => {
    if (!currentMeta) {
      onToast({ message: 'No metadata version available to attach contacts to.', type: 'info' })
      return
    }

    const registrarContacts = contacts.filter(c => c.type === 'Registrar' && c.email.trim()).map(c => ({ email: c.email.trim() }))
    const hostingContacts = contacts.filter(c => c.type === 'Hosting' && c.email.trim()).map(c => ({ email: c.email.trim() }))
    
    try {
      await updateTargetMetadata(finding.id, currentMeta.id, {
        registrar_contacts: registrarContacts,
        hosting_contacts: hostingContacts
      })
      onToast({ message: 'Contacts saved to metadata version', type: 'success' })
      fetchData() // Refresh to load latest meta
    } catch (e: any) {
      onToast({ message: `Failed to save contacts: ${e.message}`, type: 'error' })
    }
  }

  const currentMeta = useMemo(() => metadataHistory.find(m => m.is_current) ?? null, [metadataHistory])
  // Initialize editable contacts when meta changes
  useEffect(() => {
    setContacts([
      { id: '1', type: 'Registrar', email: currentMeta?.registrar_contacts?.[0]?.email || '' },
      { id: '2', type: 'Hosting', email: currentMeta?.hosting_contacts?.[0]?.email || '' },
      { id: '3', type: 'Platform', email: '' },
      { id: '4', type: 'Direct', email: '' },
      { id: '5', type: 'Government', email: '' },
    ])
  }, [currentMeta?.id])

  const heroImage = useMemo(() => {
    const latestScreenshot = evaluations.find(r => r.screenshot_path)
    if (latestScreenshot) return screenshotUrl(finding.id, latestScreenshot.id)
    return getPreviewImage(finding)
  }, [evaluations, finding])

  const handleCreateLetter = (email?: string, templateId?: number) => {
    setPrefilledRecipientEmail(email)
    setPrefilledTemplateId(templateId)
    setEditingDraft(null)
    setShowComplaintWizard(true)
  }

  const renderOverview = () => (
    <div className="tab-content" style={{ padding: '16px 0' }}>
      <div className="finding-overview-grid">
        
        {/* Left Column: Info & Preview */}
        <div className="finding-overview-col">
          {heroImage && (
            <div style={{ position: 'relative' }}>
              <img
                src={heroImage}
                alt="Site preview"
                style={{ width: '100%', maxHeight: '200px', objectFit: 'cover', borderRadius: '8px', border: '1px solid var(--border)', cursor: 'pointer' }}
                onClick={() => onScreenshot(heroImage)}
              />
            </div>
          )}
          
          <div style={{ display: 'grid', gridTemplateColumns: 'auto 1fr', gap: '8px 16px', background: 'var(--bg-surface)', padding: '12px', borderRadius: '8px', border: '1px solid var(--border)', fontSize: '13px' }}>
            <span className="mobile-hide" style={{ color: 'var(--text-muted)' }}>Discovered:</span>
            <span style={{ fontWeight: 500 }}>{formatDate(finding.discovered_at)}</span>
            
            {finding.matched_keyword && (
              <>
                <span className="mobile-hide" style={{ color: 'var(--text-muted)' }}>Keywords:</span>
                <span style={{ fontWeight: 500, display: 'flex', gap: '4px', flexWrap: 'wrap' }}>
                  {finding.matched_keyword.split(' ').filter(Boolean).map((t, i) => (
                    <span key={i} style={{ background: 'rgba(66,134,244,0.12)', color: 'var(--accent)', padding: '1px 6px', borderRadius: '4px', fontSize: '11px' }}>#{t}</span>
                  ))}
                </span>
              </>
            )}
            
            <span className="mobile-hide" style={{ color: 'var(--text-muted)' }}>Source:</span>
            <span style={{ fontWeight: 500 }}>{finding.source}</span>
          </div>

          <div>
            <div className="field-label mobile-hide">Description</div>
            <textarea
              className="textarea"
              style={{ width: '100%', minHeight: '80px', fontSize: '13px', lineHeight: '1.6', resize: 'vertical' }}
              defaultValue={finding.description || 'No description provided'}
              readOnly
            />
          </div>
        </div>

        {/* Right Column: Editing & Controls */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
          <div style={{ background: 'var(--bg-surface)', padding: '16px', borderRadius: '8px', border: '1px solid var(--border)', display: 'flex', flexDirection: 'column', gap: '12px' }}>
            <div className="finding-overview-status-grid">
              <div className="finding-overview-status-item">
                <div className="field-label mobile-hide">Threat</div>
                <select className="select select-sm w-full" value={editorState.threat_level}
                  onChange={e => setEditorState({ ...editorState, threat_level: e.target.value })}>
                  <option value="low">Low</option>
                  <option value="medium">Medium</option>
                  <option value="high">High</option>
                  <option value="critical">Critical</option>
                </select>
              </div>
              <div className="finding-overview-status-item">
                <div className="field-label mobile-hide">Status</div>
                <select className="select select-sm w-full" value={editorState.entry_status}
                  onChange={e => setEditorState({ ...editorState, entry_status: e.target.value })}>
                  <option value="active">Active</option>
                  <option value="resolved">Resolved</option>
                </select>
              </div>
              <div className="finding-overview-status-item">
                <div className="field-label">Escalation</div>
                <select className="select select-sm w-full" value={editorState.escalation_status}
                  onChange={e => setEditorState({ ...editorState, escalation_status: e.target.value })}>
                  <option value="none">None</option>
                  <option value="letter_drafted">Drafted</option>
                  <option value="letter_sent">Sent</option>
                  <option value="escalated">Escalated</option>
                </select>
              </div>
            </div>

            <div>
              <div className="field-label mobile-hide">Comment</div>
              <textarea className="textarea" rows={2} style={{ fontSize: '13px' }} value={editorState.entry_comment}
                onChange={e => setEditorState({ ...editorState, entry_comment: e.target.value })} />
            </div>

            <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
              <button className="btn btn-sm btn-primary" onClick={saveMetadata} disabled={saving}>
                {saving ? 'Saving...' : 'Save Meta Changes'}
              </button>
            </div>
          </div>

          <div style={{ background: 'var(--bg-surface)', padding: '16px', borderRadius: '8px', border: '1px solid var(--border)' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '12px' }}>
              <h4 style={{ margin: 0, fontSize: '14px' }}>Contacts / Recipients</h4>
            </div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
              {contacts.map((c, i) => (
                <div key={c.id} style={{ display: 'flex', gap: '8px' }}>
                  <input className="input input-sm" style={{ width: '100px' }} value={c.type} disabled={['Registrar', 'Hosting'].includes(c.type)} onChange={e => {
                    const copy = [...contacts]; copy[i].type = e.target.value; setContacts(copy);
                  }} placeholder="Type" />
                  <input className="input input-sm" style={{ flex: 1 }} value={c.email} onChange={e => {
                    const copy = [...contacts]; copy[i].email = e.target.value; setContacts(copy);
                  }} placeholder="name@example.com" />
                  {!['Registrar', 'Hosting'].includes(c.type) && (
                    <button className="btn btn-xs btn-ghost" style={{ opacity: 0.7 }} onClick={() => {
                      setContacts(contacts.filter(x => x.id !== c.id))
                    }}>&times;</button>
                  )}
                </div>
              ))}
              <div style={{ display: 'flex', justifyContent: 'space-between', marginTop: '8px' }}>
                <div></div>
                <button className="btn btn-xs btn-primary" onClick={handleSaveContacts}>Save Contacts</button>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  )

  const JsonTree = ({ data, level = 0 }: { data: any, level?: number }) => {
    if (data === null) return <span className="jt-null">null</span>
    if (typeof data === 'undefined') return <span className="jt-undef">undefined</span>
    if (typeof data === 'string') return <span className="jt-string">"{data}"</span>
    if (typeof data === 'number') return <span className="jt-number">{data}</span>
    if (typeof data === 'boolean') return <span className="jt-bool">{data ? 'true' : 'false'}</span>

    if (Array.isArray(data)) {
      if (data.length === 0) return <span>[]</span>
      return (
        <div className="jt-arr" style={{ marginLeft: level > 0 ? 16 : 0 }}>
          <div className="jt-bracket">[</div>
          {data.map((item, i) => (
            <div key={i} className="jt-item">
              <JsonTree data={item} level={level + 1} />
              {i < data.length - 1 && <span className="jt-comma">,</span>}
            </div>
          ))}
          <div className="jt-bracket">]</div>
        </div>
      )
    }

    if (typeof data === 'object') {
      const keys = Object.keys(data)
      if (keys.length === 0) return <span>{'{ }'}</span>
      return (
        <div className="jt-obj" style={{ marginLeft: level > 0 ? 16 : 0 }}>
          <div className="jt-bracket">{'{'}</div>
          {keys.map((key, i) => (
            <div key={key} className="jt-kv">
              <span className="jt-key">"{key}"</span>: <JsonTree data={data[key]} level={level + 1} />
              {i < keys.length - 1 && <span className="jt-comma">,</span>}
            </div>
          ))}
          <div className="jt-bracket">{'}'}</div>
        </div>
      )
    }
    return <span>{String(data)}</span>
  }

  const renderMetadata = () => (
    <div className="tab-content">
      <div className="metadata-container">
        <div className="metadata-actions" style={{ flexDirection: 'column', alignItems: 'flex-end', gap: 8 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>(Categorizes as Website, Platform, App)</span>
            <button className="btn btn-sm" disabled={classifying} onClick={async () => {
              setClassifying(true)
              try {
                const updated = await classifyFinding(finding.id)
                onUpdated(updated)
                onToast({ message: `Classified as: ${updated.target_type}`, type: 'success' })
              } catch (e: any) {
                onToast({ message: `Failed: ${e.message}`, type: 'error' })
              } finally { setClassifying(false) }
            }}>
              Re-evaluate Target Type
            </button>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>(Fetches new screenshot and evaluates evidence)</span>
            <button className="btn btn-sm btn-primary" disabled={evaluating} onClick={async () => {
              setEvaluating(true)
              try {
                await evaluateFinding(finding.id)
                fetchData()
                onToast({ message: 'Scan complete', type: 'success' })
              } catch (e: any) {
                onToast({ message: `Failed: ${e.message}`, type: 'error' })
              } finally { setEvaluating(false) }
            }}>
              {evaluating ? 'Scanning...' : 'Run Full Scan'}
            </button>
          </div>
        </div>

        <div className="metadata-grid">
          <div className="metadata-tree-panel">
            <h4>Extracted Page Metadata</h4>
            <div className="json-tree-wrapper">
              <JsonTree data={finding.raw_data || {}} />
            </div>
          </div>
          
          <div className="metadata-side-panel">
            <details className="infra-card" style={{ marginBottom: 16 }}>
              <summary style={{ cursor: 'pointer', fontWeight: 600, color: 'var(--text-secondary)' }}>Network Info</summary>
              <div className="detail-meta" style={{ marginTop: 8 }}>
                <span className="detail-meta-label">IP Address</span>
                <span className="detail-meta-value mono">{currentMeta?.resolved_ip || 'Not resolved'}</span>
                <span className="detail-meta-label">ASN</span>
                <span className="detail-meta-value">{currentMeta?.asn || 'Unknown'}</span>
                <span className="detail-meta-label">Organization</span>
                <span className="detail-meta-value">{currentMeta?.as_org || 'Unknown'}</span>
              </div>
            </details>

            {!!currentMeta?.whois_json && (
              <div className="infra-card">
                <h4>WHOIS Highlights</h4>
                <div className="detail-meta">
                  <span className="detail-meta-label">Registrar</span>
                  <span className="detail-meta-value">{finding.domain_registrar || 'Not detected'}</span>
                  <span className="detail-meta-label">Hosting</span>
                  <span className="detail-meta-value">{finding.hosting_provider || 'Not detected'}</span>
                </div>
              </div>
            )}
          </div>
        </div>
      </div>
      
      <style>{`
        .metadata-container { display: flex; flex-direction: column; gap: 16px; height: 100%; }
        .metadata-actions { display: flex; gap: 8px; justify-content: flex-end; }
        .metadata-grid { display: grid; grid-template-columns: 1fr 300px; gap: 16px; flex: 1; overflow: hidden; }
        .metadata-tree-panel { background: var(--bg-surface); border: 1px solid var(--border); border-radius: var(--radius-md); padding: 16px; display: flex; flex-direction: column; overflow: hidden; }
        .json-tree-wrapper { flex: 1; overflow-y: auto; font-family: var(--font-mono); font-size: 12px; line-height: 1.5; padding: 8px; background: rgba(0,0,0,0.2); border-radius: 4px; }
        .jt-key { color: var(--accent); }
        .jt-string { color: #a5d6ff; }
        .jt-number { color: #79c0ff; }
        .jt-bool { color: #ff7b72; font-weight: bold; }
        .jt-null, .jt-undef { color: #8b949e; font-style: italic; }
        .jt-bracket, .jt-comma { color: var(--text-muted); }
        .jt-kv { margin-left: 16px; }
        @media (max-width: 900px) {
          .metadata-grid { grid-template-columns: 1fr; }
        }
      `}</style>
    </div>
  )


  const renderDrafts = () => {
    const drafts = complaints.filter(c => c.status === 'draft')
    return (
      <div className="tab-content">
        <div className="draft-creator-panel" style={{ background: 'var(--bg-surface)', padding: 16, borderRadius: 8, marginBottom: 20, border: '1px solid var(--border)' }}>
          <h4 style={{ margin: '0 0 12px 0', fontSize: 14 }}>Create New Draft</h4>
          <div style={{ display: 'flex', gap: 12, alignItems: 'flex-end', flexWrap: 'wrap' }}>
            <div style={{ flex: 1, minWidth: 200 }}>
              <div className="field-label">Select Recipient</div>
              <select className="select w-full" value={draftRecipient} onChange={e => setDraftRecipient(e.target.value)}>
                <option value="">-- Choose or enter custom below --</option>
                {contacts.filter(c => c.email).map(c => (
                  <option key={c.id} value={c.email}>{c.type} ({c.email})</option>
                ))}
              </select>
            </div>
            <div style={{ flex: 1, minWidth: 200 }}>
              <div className="field-label">Select Template</div>
              <select className="select w-full" value={draftTemplate} onChange={e => setDraftTemplate(Number(e.target.value) || '')}>
                <option value="">Auto-Heuristic</option>
                {templates.map(t => <option key={t.id} value={t.id}>{t.name}</option>)}
              </select>
            </div>
            <button className="btn btn-primary" onClick={() => {
              handleCreateLetter(draftRecipient || undefined, draftTemplate ? Number(draftTemplate) : undefined)
              setDraftRecipient('')
              setDraftTemplate('')
            }}>
              Draft Letter
            </button>
          </div>
        </div>

        <div className="letters-header">
          <h4>Drafts</h4>
        </div>

        <div className="letters-list">
          {drafts.length > 0 ? (
            drafts.map(c => (
              <div key={c.id} className="letter-item" style={{ cursor: 'pointer' }} onClick={async () => {
                try {
                  const fullDraft = await getComplaint(c.id)
                  setEditingDraft(fullDraft)
                  setShowComplaintWizard(true)
                } catch {
                  onToast({ message: 'Failed to load draft for editing', type: 'error' })
                }
              }}>
                <div className="letter-info">
                  <div className="letter-title">{c.customized_subject || `Draft #${c.id}`}</div>
                  <div className="letter-meta">
                    <span>To: {c.recipient_email || 'No recipient'}</span>
                    <span>Template: {c.template_name || 'Manual'}</span>
                    <span>Created: {formatDate(c.created_at || '')}</span>
                  </div>
                </div>
                <div className="letter-status-box">
                  <span className={`badge badge-status-${c.status}`}>{c.status}</span>
                  <div className="draft-actions-row" onClick={e => e.stopPropagation()}>
                    <button className="btn btn-xs btn-ghost" style={{ color: 'var(--danger)' }} onClick={async (e) => {
                      e.stopPropagation()
                      if (confirm('Delete this draft?')) {
                        await deleteComplaint(c.id)
                        fetchData()
                      }
                    }}>Delete</button>
                  </div>
                </div>
              </div>
            ))
          ) : (
            <div className="empty-state">
              <p>No complaints have been drafted for this finding yet.</p>
            </div>
          )}
        </div>
      </div>
    )
  }

  const renderHistory = () => {
    const sentLetters = complaints.filter(c => c.status === 'sent')
    return (
      <div className="tab-content">
        <div className="history-section">
          <h4>Sent Complaints</h4>
          <div className="letters-list">
            {sentLetters.length > 0 ? (
              sentLetters.map(c => (
                <div key={c.id} className="letter-item sent">
                  <div className="letter-info">
                    <div className="letter-title">{c.customized_subject}</div>
                    <div className="letter-meta">
                      <span>To: {c.recipient_email}</span>
                      <span>Sent: {formatDate(c.sent_at || '')}</span>
                    </div>
                  </div>
                  <div className="letter-status-box">
                    <span className="badge badge-status-sent">Sent</span>
                  </div>
                </div>
              ))
            ) : <p className="empty-text">No complaints have been sent yet.</p>}
          </div>
        </div>

        <div className="history-section" style={{ marginTop: 24 }}>
          <h4>Evaluation History</h4>
          <div className="history-list">
            {evaluations.map(run => (
              <div key={run.id} className="history-item">
                <div className="history-info">
                  <div className="history-date">{formatDate(run.created_at)}</div>
                  <div className="history-status">
                    Status: {run.http_status || 'N/A'} | Available: {run.is_available ? 'Yes' : 'No'}
                  </div>
                </div>
                {run.screenshot_path && (
                  <button className="btn btn-xs" onClick={() => onScreenshot(screenshotUrl(finding.id, run.id))}>
                    View Screenshot
                  </button>
                )}
              </div>
            ))}
          </div>
        </div>
        
        <style>{`
          .history-section h4 { margin-bottom: 12px; font-size: 14px; color: var(--text-muted); border-bottom: 1px solid var(--border); padding-bottom: 4px; }
          .letter-item.sent { border-left: 3px solid var(--success); }
          .draft-actions-row { display: flex; gap: 4px; margin-top: 4px; }
        `}</style>
      </div>
    )
  }

  return (
    <div className="finding-detail-container">
      {onClose && (
        <div className="mobile-back-btn" onClick={onClose}>
          &larr; Back to List
        </div>
      )}
      <div className="detail-header">
        <div className="detail-top-bar">
          <div className="detail-title-group">
            <h2 className="detail-domain">{finding.domain || 'Finding Details'}</h2>
            <div className="detail-url">
              <a href={finding.url || '#'} target="_blank" rel="noopener noreferrer">{finding.url}</a>
            </div>
          </div>
          <div className="detail-badges">
            <ThreatBadge level={finding.threat_level} />
            <StatusBadge status={finding.status} />
            <EntryStatusBadge status={finding.entry_status} />
          </div>
        </div>

        <FindingActions
          finding={finding}
          onStatusChange={onStatusChange}
          onConfirm={onConfirm}
          onAssignToCase={onAssignToCase}
          onWhitelist={onWhitelist}
          onDelete={onDelete}
        />
      </div>

      <div className="tabs-navigation">
        <button className={`tab-btn ${activeTab === 'overview' ? 'active' : ''}`} onClick={() => setActiveTab('overview')}>Overview</button>
        <button className={`tab-btn ${activeTab === 'drafts' ? 'active' : ''}`} onClick={() => setActiveTab('drafts')}>Drafts ({complaints.filter(c => c.status === 'draft').length})</button>
        <button className={`tab-btn ${activeTab === 'history' ? 'active' : ''}`} onClick={() => setActiveTab('history')}>History</button>
        <button className={`tab-btn ${activeTab === 'metadata' ? 'active' : ''}`} onClick={() => setActiveTab('metadata')}>Metadata</button>
      </div>

      <div className="tab-viewport">
        {loading && activeTab !== 'overview' ? <div className="loader">Loading...</div> : (
          <>
            {activeTab === 'overview' && renderOverview()}
            {activeTab === 'metadata' && renderMetadata()}
            {activeTab === 'drafts' && renderDrafts()}
            {activeTab === 'history' && renderHistory()}
          </>
        )}
      </div>

      {showComplaintWizard && (
        <ComplaintWizard
          findingIds={[finding.id]}
          recipientEmail={prefilledRecipientEmail}
          initialTemplateId={prefilledTemplateId}
          initialDraft={editingDraft}
          onClose={() => {
            setShowComplaintWizard(false)
            setEditingDraft(null)
            fetchData() // Refresh complaints list
          }}
          onToast={onToast}
        />
      )}
    </div>
  )
}
