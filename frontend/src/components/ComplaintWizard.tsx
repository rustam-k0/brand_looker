import { useState, useEffect, useMemo } from 'react'
import type { ComplaintDraft, ComplaintTemplate } from '../types'
import { createComplaintDraft, updateComplaint, listTemplates, sendComplaint, previewComplaint } from '../api/client'
import RichTextEditor from './RichTextEditor'

interface Props {
  findingIds: number[]
  caseId?: number
  recipientEmail?: string
  initialTemplateId?: number
  initialDraft?: ComplaintDraft | null
  onClose: () => void
  onToast: (t: { message: string; type: 'success' | 'error' | 'info' }) => void
}

type Step = 'setup' | 'edit'

export default function ComplaintWizard({ findingIds, caseId, recipientEmail, initialTemplateId, initialDraft, onClose, onToast }: Props) {
  const [step, setStep] = useState<Step>(initialTemplateId || initialDraft ? 'edit' : 'setup')
  const [draft, setDraft] = useState<ComplaintDraft | null>(initialDraft || null)
  const [loading, setLoading] = useState(!initialDraft)
  const [saving, setSaving] = useState(false)
  const [sending, setSending] = useState(false)
  const [emailBody, setEmailBody] = useState('')
  const [claimText, setClaimText] = useState('')
  const [templates, setTemplates] = useState<ComplaintTemplate[]>([])
  const [selectedTemplateId, setSelectedTemplateId] = useState<number | ''>(initialTemplateId || '')
  const [activeEditor, setActiveEditor] = useState<'email' | 'claim'>('email')

  const [saved, setSaved] = useState(false)

  const fetchTemplates = async () => {
    try {
      const ts = await listTemplates()
      setTemplates(ts)
    } catch (e) {
      console.error(e)
    }
  }

  const fetchDraft = async (templateId?: number) => {
    if (initialDraft && !templateId) {
      setDraft(initialDraft)
      setEmailBody(initialDraft.customized_email_body?.replace(/\n/g, '<br>') || '')
      setClaimText(initialDraft.customized_claim_text?.replace(/\n/g, '<br>') || '')
      setLoading(false)
      return
    }
    setLoading(true)
    try {
      const d = await previewComplaint(findingIds, caseId, templateId)
      if (recipientEmail && !templateId) {
        d.recipient_email = recipientEmail
      }
      setDraft(d)
      setEmailBody(d.customized_email_body?.replace(/\n/g, '<br>') || '')
      setClaimText(d.customized_claim_text?.replace(/\n/g, '<br>') || '')
    } catch (err: any) {
      onToast({ message: `Failed to generate preview: ${err.message}`, type: 'error' })
      onClose()
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    fetchTemplates()
    // If we have an initialTemplateId, we might be editing an EXISTING draft or starting with a template.
    // Actually, initialTemplateId in this wizard usually means "Start with this template".
    fetchDraft(initialTemplateId)
  }, [findingIds, caseId, initialTemplateId])

  const handleClose = () => {
    onClose()
  }

  useEffect(() => {
    const handleEsc = (e: KeyboardEvent) => {
      if (e.key === 'Escape') handleClose()
    }
    window.addEventListener('keydown', handleEsc)
    return () => window.removeEventListener('keydown', handleEsc)
  }, [handleClose])

  const handleSave = async () => {
    if (!draft) return
    setSaving(true)
    try {
      let savedDraft: ComplaintDraft
      if (!draft.id) {
        // Create new draft from preview content
        savedDraft = await createComplaintDraft(findingIds, caseId, selectedTemplateId || undefined, {
          recipient_email: draft.recipient_email,
          customized_subject: draft.customized_subject,
          customized_email_body: emailBody,
          customized_claim_text: claimText,
        })
      } else {
        // Update existing draft
        savedDraft = await updateComplaint(draft.id, {
          recipient_email: draft.recipient_email,
          customized_subject: draft.customized_subject,
          customized_email_body: emailBody,
          customized_claim_text: claimText,
          status: 'draft'
        })
      }
      setDraft(savedDraft)
      setSaved(true)
      onToast({ message: 'Complaint draft saved.', type: 'success' })
      return true
    } catch (err: any) {
      onToast({ message: `Failed to save: ${err.message}`, type: 'error' })
      return false
    } finally {
      setSaving(false)
    }
  }

  const handleSend = async () => {
    if (!draft?.recipient_email) {
      onToast({ message: 'Recipient email is required.', type: 'error' })
      return
    }
    const saved = await handleSave()
    if (!saved) return
    
    setSending(true)
    try {
      await sendComplaint(draft.id)
      setSaved(true)
      onToast({ message: 'Complaint sent successfully.', type: 'success' })
      onClose()
    } catch (err: any) {
      onToast({ message: `Failed to send: ${err.message}`, type: 'error' })
    } finally {
      setSending(false)
    }
  }

  const selectedTemplate = useMemo(() => 
    templates.find(t => t.id === selectedTemplateId), 
    [templates, selectedTemplateId]
  )

  if (loading) {
    return (
      <div className="modal-overlay">
        <div className="modal-content-compact loader-box" style={{ background: 'var(--bg-elevated)', padding: '40px', borderRadius: '12px', textAlign: 'center' }}>
          <div className="spinner" style={{ margin: '0 auto 12px' }} />
          <p>Preparing documents...</p>
        </div>
      </div>
    )
  }

  if (!draft) return null

  return (
    <div className="modal-overlay">
      <div className="modal-card wide refactor-modal">
        <div className="modal-header">
          <div className="title-group">
            <h3>{step === 'setup' ? 'Complaint Setup' : 'Edit Legal Notice'}</h3>
            <span className="badge badge-source" style={{ marginLeft: 12 }}>Finding #{findingIds[0]} &bull; {draft.escalation_level}</span>
          </div>
          <button className="close-btn" onClick={handleClose}>&times;</button>
        </div>

        <div className="modal-content-layout">
          <div className="modal-main-area">
            {step === 'setup' ? (
              <div className="setup-step">
                <div className="field-group">
                  <label className="field-label">Recipient Address</label>
                  <input 
                    className="input w-full" 
                    value={draft.recipient_email || ''} 
                    onChange={e => setDraft({ ...draft, recipient_email: e.target.value })} 
                    placeholder="abuse@..." 
                  />
                </div>

                <div className="field-group">
                  <label className="field-label">Template (Stencil)</label>
                  <div className="template-grid">
                    <div 
                      className={`template-option ${!selectedTemplateId ? 'active' : ''}`}
                      onClick={() => {
                        setSelectedTemplateId('')
                        fetchDraft()
                      }}
                    >
                      <strong>Auto-Heuristic</strong>
                      <span>Best guess based on source</span>
                    </div>
                    {templates.map(t => (
                      <div 
                        key={t.id} 
                        className={`template-option ${selectedTemplateId === t.id ? 'active' : ''}`}
                        onClick={() => {
                          setSelectedTemplateId(t.id)
                          fetchDraft(t.id)
                        }}
                      >
                        <strong>{t.name}</strong>
                        <span>{t.recipient_type}</span>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            ) : (
              <div className="edit-step">
                <div className="field-group">
                  <label className="field-label">Subject Line</label>
                  <input 
                    className="input w-full bold-input subject-input-large" 
                    value={draft.customized_subject || ''} 
                    onChange={e => setDraft({ ...draft, customized_subject: e.target.value })} 
                  />
                </div>

                <div className="editor-tabs-container">
                  <div className="tabs-header">
                    <button 
                      className={`editor-tab-btn ${activeEditor === 'email' ? 'active' : ''}`}
                      onClick={() => setActiveEditor('email')}
                    >
                      Email Body
                    </button>
                    <button 
                      className={`editor-tab-btn ${activeEditor === 'claim' ? 'active' : ''}`}
                      onClick={() => setActiveEditor('claim')}
                    >
                      Formal Attachment
                    </button>
                  </div>
                  
                  <div className="tab-viewport" style={{ padding: 0 }}>
                    <div className="editor-pane-fixed">
                      {activeEditor === 'email' ? (
                        <RichTextEditor content={emailBody} onChange={setEmailBody} height={600} />
                      ) : (
                        <RichTextEditor content={claimText} onChange={setClaimText} height={600} />
                      )}
                    </div>
                  </div>
                </div>
              </div>
            )}
          </div>

          <div className="modal-sidebar">
            <div className="sidebar-section">
              <h4>Draft Information</h4>
              <div className="sidebar-entity">
                <div className="entity-name">Target Brand</div>
                <div className="entity-email">Configured brand profile</div>
              </div>
              <div className="sidebar-entity" style={{ marginTop: 8 }}>
                <div className="entity-name">Escalation</div>
                <div className="entity-email" style={{ textTransform: 'capitalize' }}>{draft.escalation_level}</div>
              </div>
            </div>

            {selectedTemplate?.variables_schema && (
              <div className="sidebar-section">
                <h4>Placeholders</h4>
                <p className="sidebar-hint">Filled from finding metadata and brand settings</p>
                <div className="placeholder-list">
                  {Object.entries(selectedTemplate.variables_schema).map(([key, desc]) => (
                    <code key={key} title={desc as string}>{key}</code>
                  ))}
                </div>
              </div>
            )}
          </div>
        </div>

        <div className="modal-footer">
          <button className="btn btn-ghost" onClick={handleClose}>Cancel</button>
          <div className="flex-spacer" style={{ flex: 1 }} />
          {step === 'setup' ? (
            <button className="btn btn-primary" onClick={() => setStep('edit')}>
              Continue to Editor &rarr;
            </button>
          ) : (
            <>
              <button className="btn btn-ghost" onClick={() => setStep('setup')}>&larr; Back</button>
              <button className="btn" onClick={handleSave} disabled={saving || sending}>
                {saving ? 'Saving...' : 'Save Draft'}
              </button>
              <button className="btn btn-primary" onClick={handleSend} disabled={saving || sending || !draft.recipient_email}>
                {sending ? 'Sending...' : 'Send Now'}
              </button>
            </>
          )}
        </div>
      </div>

      <style>{`
        .template-grid {
          display: grid;
          grid-template-columns: repeat(auto-fill, minmax(200px, 1fr));
          gap: 12px;
          margin-top: 8px;
        }
        .template-option {
          padding: 12px;
          border: 1px solid var(--border);
          border-radius: var(--radius-md);
          cursor: pointer;
          transition: all var(--transition);
          display: flex;
          flex-direction: column;
        }
        .template-option:hover { background: var(--bg-surface-hover); }
        .template-option.active { border-color: var(--accent); background: var(--bg-surface-hover); box-shadow: 0 0 0 2px var(--accent-bg); }
        .template-option strong { font-size: 13px; margin-bottom: 2px; }
        .template-option span { font-size: 11px; color: var(--text-muted); }

        .bold-input { font-weight: 700; font-size: 15px; }
        .w-full { width: 100%; }
      `}</style>
    </div>
  )
}
