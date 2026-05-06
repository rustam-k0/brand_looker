import { useState, useEffect } from 'react'
import { ComplaintTemplate, RecipientType, LegalEntity } from '../types'
import { listTemplates, createTemplate, updateTemplate, deleteTemplate, listLegalEntities, migrateTemplatePlaceholders } from '../api/client'
import RichTextEditor from '../components/RichTextEditor'

type EditorTab = 'email' | 'claim'

interface Props {
  onToast?: (t: { message: string; type: 'success' | 'error' | 'info' }) => void
}

export default function Templates({ onToast }: Props) {
  const [templates, setTemplates] = useState<ComplaintTemplate[]>([])
  const [legalEntities, setLegalEntities] = useState<LegalEntity[]>([])
  const [loading, setLoading] = useState(true)
  const [editingTemplate, setEditingTemplate] = useState<Partial<ComplaintTemplate> | null>(null)
  const [activeTab, setActiveTab] = useState<EditorTab>('email')
  const [filterType, setFilterType] = useState<RecipientType | 'all'>('all')
  const [lastFocusedEditor, setLastFocusedEditor] = useState<string>('editor-email')
  const [migrating, setMigrating] = useState(false)

  useEffect(() => {
    loadData()
  }, [])

  useEffect(() => {
    const handleEsc = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setEditingTemplate(null)
    }
    window.addEventListener('keydown', handleEsc)
    return () => window.removeEventListener('keydown', handleEsc)
  }, [])

  const loadData = async () => {
    setLoading(true)
    try {
      const [tData, lData] = await Promise.all([
        listTemplates(),
        listLegalEntities()
      ])
      setTemplates(tData)
      setLegalEntities(lData)
    } catch (err) {
      console.error('Failed to load templates or entities:', err)
    } finally {
      setLoading(false)
    }
  }

  const handleSave = async () => {
    if (!editingTemplate || !editingTemplate.name) return
    try {
      if (editingTemplate.id) {
        await updateTemplate(editingTemplate.id, editingTemplate)
      } else {
        const payload = { ...editingTemplate }
        if (!payload.name && payload.subject_template) {
          payload.name = payload.subject_template.substring(0, 50) + '_' + Date.now()
        }
        await createTemplate(payload as Omit<ComplaintTemplate, 'id'>)
      }
      setEditingTemplate(null)
      loadData()
    } catch (err) {
      console.error('Failed to save template:', err)
    }
  }

  const handleDelete = async (id: number) => {
    if (!confirm('Are you sure you want to delete this template?')) return
    try {
      await deleteTemplate(id)
      loadData()
    } catch (err) {
      console.error('Failed to delete template:', err)
    }
  }

  const filterTabs = ['all', 'custom'] as const
  const allRecipientTypes: RecipientType[] = ['registrar', 'hosting', 'platform', 'direct', 'custom']

  const filteredTemplates = filterType === 'all' 
    ? templates 
    : templates.filter(t => t.recipient_type === filterType)

  const getEntitiesForType = (type: string) => {
    return legalEntities.filter(e => e.entity_type === type)
  }
  const placeholderFallback: Record<string, string> = {
    recipient_name: 'recipient_name',
    recipient_email: 'recipient_email',
    brand_name: 'brand_name',
    domains: 'domains',
    urls: 'urls',
    registrar: 'registrar',
    hosting_provider: 'hosting_provider',
    registrar_email: 'registrar_email',
    hosting_email: 'hosting_email',
  }
  const placeholderEntries = Object.entries(editingTemplate?.variables_schema || placeholderFallback)

  if (loading && !templates.length) return <div className="p-4">Loading templates...</div>

  return (
    <div className="view-container">
      <div className="view-header">
        <div className="header-left">
          <h2>Complaint Templates</h2>
          <div className="filter-tabs">
            {filterTabs.map(t => (
              <button 
                key={t} 
                className={`filter-tab ${filterType === t ? 'active' : ''}`}
                onClick={() => setFilterType(t as any)}
              >
                {t}
              </button>
            ))}
          </div>
        </div>
        <button 
          className="btn btn-primary"
          onClick={() => {
            setEditingTemplate({ 
              name: '', 
              recipient_type: 'hosting',
              subject_template: 'Trademark / Impersonation Notice: {brand_name} - {domains}', 
              body_template: '<p>Dear {recipient_name},</p><p>We are writing to you regarding potential unauthorized use of the {brand_name} trademark or brand identity.</p>', 
              claim_template: '',
              variables_schema: {}
            })
            setActiveTab('email')
          }}
        >
          + Create custom template
        </button>
        <button
          className="btn btn-secondary"
          disabled={migrating}
          onClick={async () => {
            setMigrating(true)
            try {
              const result = await migrateTemplatePlaceholders(true)
              await loadData()
              onToast?.({ message: `Migrated ${result.changed} template(s)`, type: 'success' })
            } catch (err: any) {
              onToast?.({ message: `Migration failed: ${err.message}`, type: 'error' })
            } finally {
              setMigrating(false)
            }
          }}
        >
          {migrating ? 'Migrating...' : 'Migrate Placeholders'}
        </button>
      </div>

      <div className="templates-grid-view">
        <table className="templates-table">
          <thead>
            <tr>
              <th>Subject</th>
              {filterType === 'all' && <th style={{ width: '80px' }}>Type</th>}
              <th style={{ width: '200px' }}>Recipients</th>
              <th style={{ width: '60px', textAlign: 'center' }}></th>
            </tr>
          </thead>
          <tbody>
            {filteredTemplates.length === 0 ? (
              <tr><td colSpan={5} className="empty-state">No templates found for this category.</td></tr>
            ) : (
              filteredTemplates.map(t => {
                const entities = getEntitiesForType(t.recipient_type)
                const hasEmail = !!t.body_template?.trim()
                const hasClaim = !!t.claim_template?.trim()
                
                return (
                  <tr key={t.id} className="clickable-row" onClick={() => {
                    setEditingTemplate(t)
                    setActiveTab('email')
                  }}>
                    <td data-label="Email Subject">
                      <div className="template-name">{t.subject_template || t.name}</div>
                    </td>
                    {filterType === 'all' && (
                      <td data-label="Type">
                        <span className={`recipient-badge recipient-${t.recipient_type} text-xs`}>
                          {t.recipient_type}
                        </span>
                      </td>
                    )}
                    <td data-label="Recipient Directory">
                      <div className="entity-list-vertical" onClick={e => e.stopPropagation()}>
                        {entities.map(e => (
                          <div key={e.id} className="entity-item-row" onClick={() => {
                            if (e.email) {
                              navigator.clipboard.writeText(e.email);
                              alert(`Copied: ${e.email}`);
                            }
                          }} title={e.email ? "Click to copy email" : ""}>
                            <span className="entity-name-text">{e.name}</span>
                            {e.email && <span className="entity-email-text">{e.email}</span>}
                          </div>
                        ))}
                        {entities.length === 0 && <span className="text-muted text-xs">No known emails</span>}
                      </div>
                    </td>
                    <td data-label="Delete" style={{ textAlign: 'center' }} onClick={e => e.stopPropagation()}>
                      <button className="btn btn-xs btn-danger" onClick={() => handleDelete(t.id)}>Delete</button>
                    </td>
                  </tr>
                )
              })
            )}
          </tbody>
        </table>
      </div>

      {editingTemplate && (
        <div className="modal-overlay" onClick={() => setEditingTemplate(null)}>
          <div className="modal-card wide refactor-modal" onClick={e => e.stopPropagation()}>
            <div className="modal-header">
              <div className="title-group">
                <h3>{editingTemplate.id ? 'Edit Template' : 'New Template'}</h3>
              </div>
              <button className="close-btn" onClick={() => setEditingTemplate(null)}>&times;</button>
            </div>
            
            <div className="modal-content-layout">
              <div className="modal-main-area">
                <div className="editor-controls">
                  <div className="field-group recipient-type-selector">
                    <label className="field-label">Category</label>
                    <select 
                      className="select w-full"
                      value={editingTemplate.recipient_type || 'hosting'}
                      onChange={e => setEditingTemplate({...editingTemplate, recipient_type: e.target.value as RecipientType})}
                    >
                      {allRecipientTypes.map(t => (
                        <option key={t} value={t}>{t.charAt(0).toUpperCase() + t.slice(1)}</option>
                      ))}
                    </select>
                  </div>

                  <div className="field-group subject-field-group">
                    <label className="field-label">Subject</label>
                    <input 
                      className="input w-full" 
                      style={{ fontSize: '14px', fontWeight: 600, padding: '10px 14px', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}
                      placeholder="Trademark Infringement Notice: {brand_name} / {domains}"
                      value={editingTemplate.subject_template || ''} 
                      onChange={e => setEditingTemplate({...editingTemplate, subject_template: e.target.value})} 
                    />
                  </div>

                  <div className="field-row" style={{ display: 'none' }}>
                    <div className="field-group flex-3">
                      <label className="field-label">Internal Name</label>
                      <input 
                        className="input w-full" 
                        placeholder="e.g. Hosting Abuse Notice (Standard)"
                        value={editingTemplate.name || ''} 
                        onChange={e => setEditingTemplate({...editingTemplate, name: e.target.value})} 
                      />
                    </div>
                  </div>

                  <div className="editor-tabs-container">
                    <div className="tabs-header">
                      <button 
                        className={`editor-tab-btn ${activeTab === 'email' ? 'active' : ''}`}
                        onClick={() => setActiveTab('email')}
                      >
                        Email Body
                      </button>
                      <button 
                        className={`editor-tab-btn ${activeTab === 'claim' ? 'active' : ''}`}
                        onClick={() => setActiveTab('claim')}
                      >
                        Attachment Content
                      </button>
                    </div>

                    <div className="tab-viewport">
                      {activeTab === 'email' && (
                        <div className="editor-section">
                          <div className="editor-pane-fixed">
                            <RichTextEditor 
                              content={editingTemplate.body_template || ''} 
                              onChange={c => setEditingTemplate({...editingTemplate, body_template: c})} 
                              id="editor-email"
                              onFocus={() => setLastFocusedEditor('editor-email')}
                              height={700}
                            />
                          </div>
                        </div>
                      )}

                      {activeTab === 'claim' && (
                        <div className="editor-section">
                          <div className="editor-pane-fixed">
                            <RichTextEditor 
                              content={editingTemplate.claim_template || ''} 
                              onChange={c => setEditingTemplate({...editingTemplate, claim_template: c})} 
                              id="editor-claim"
                              onFocus={() => setLastFocusedEditor('editor-claim')}
                              height={700}
                            />
                          </div>
                        </div>
                      )}
                    </div>
                  </div>
                </div>
              </div>

              <div className="modal-sidebar">
                <div className="sidebar-section">
                  <h4>Target Recipients</h4>
                  <p className="sidebar-hint">Services using this preset:</p>
                  <div className="sidebar-entity-list">
                    {getEntitiesForType(editingTemplate.recipient_type || '').map(e => (
                      <div key={e.id} className="sidebar-entity">
                        <div className="entity-name">{e.name}</div>
                        <div className="entity-email">{e.email || 'No email set'}</div>
                      </div>
                    ))}
                    {getEntitiesForType(editingTemplate.recipient_type || '').length === 0 && (
                      <div className="empty-sidebar">No entities found for this type.</div>
                    )}
                  </div>
                </div>

                <div className="sidebar-section">
                  <h4>Placeholders</h4>
                  <p className="sidebar-hint">Click to edit and insert:</p>
                  <ul className="placeholder-list">
                    {placeholderEntries.map(([variableName, variableDescription]) => {
                      const key = `{${variableName}}`
                      const fallbackValue = variableName === 'domains'
                        ? 'example.com'
                        : variableName === 'urls'
                          ? 'https://example.com/pirate'
                          : variableName === 'recipient_name'
                            ? 'Abuse Team'
                            : `${variableDescription || variableName}`
                      return (
                      <li key={key}>
                        <button 
                          className="placeholder-btn"
                          onClick={() => {
                            const newVal = prompt(`Enter value to replace ${key} everywhere:`, fallbackValue)
                            if (newVal !== null) {
                              const emailEditor = (window as any).tinymce?.get('editor-email');
                              const claimEditor = (window as any).tinymce?.get('editor-claim');
                              
                              let updatedEmail = editingTemplate?.body_template || '';
                              let updatedClaim = editingTemplate?.claim_template || '';
                              let updatedSubject = editingTemplate?.subject_template || '';

                              if (emailEditor) {
                                updatedEmail = emailEditor.getContent().split(key).join(newVal);
                                emailEditor.setContent(updatedEmail);
                              }
                              
                              if (claimEditor) {
                                updatedClaim = claimEditor.getContent().split(key).join(newVal);
                                claimEditor.setContent(updatedClaim);
                              }

                              if (updatedSubject) {
                                updatedSubject = updatedSubject.split(key).join(newVal);
                              }

                              setEditingTemplate(prev => ({ 
                                ...prev!, 
                                body_template: updatedEmail,
                                claim_template: updatedClaim,
                                subject_template: updatedSubject
                              }));
                            }
                          }}
                        >
                          <code>{key}</code>
                        </button>
                      </li>
                      )
                    })}
                  </ul>
                </div>
              </div>
            </div>

            <div className="modal-footer">
              <div className="footer-left">
                {/* Internal Description removed as requested */}
              </div>
              <div className="footer-right">
                <button className="btn btn-ghost" onClick={() => setEditingTemplate(null)}>Cancel</button>
                <button className="btn btn-primary" onClick={handleSave}>Save Template Package</button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
