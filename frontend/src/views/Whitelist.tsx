import { useState, useEffect, useCallback, useRef } from 'react'
import type { WhitelistEntry } from '../types'
import { listWhitelist, addToWhitelist, removeFromWhitelist } from '../api/client'
import { useCompactLayout } from '../hooks/useCompactLayout'
import WhitelistRow from '../components/WhitelistRow'
import WhitelistDetail from '../components/WhitelistDetail'

interface Props {
  onToast: (t: { message: string; type: 'success' | 'error' | 'info' }) => void
  initialId?: number
  onUrlChange: (id: number | null) => void
}

export default function WhitelistView({ onToast, initialId, onUrlChange }: Props) {
  const isCompact = useCompactLayout()
  const [entries, setEntries] = useState<WhitelistEntry[]>([])
  const [loading, setLoading] = useState(true)
  const [newDomain, setNewDomain] = useState('')
  const [newType, setNewType] = useState('domain')
  const [adding, setAdding] = useState(false)
  const [searchQ, setSearchQ] = useState('')
  const [filterType, setFilterType] = useState('all')
  const [removing, setRemoving] = useState<number | null>(null)
  const [activeId, setActiveId] = useState<number | null>(initialId ?? null)
  const [cursorIdx, setCursorIdx] = useState(0)

  const splitListRef = useRef<HTMLDivElement>(null)

  const load = async () => {
    setLoading(true)
    try {
      const data = await listWhitelist()
      setEntries(data)
      if (data.length > 0 && activeId === null && !isCompact) {
        setActiveId(data[0].id)
      }
    } catch (e: any) {
      onToast({ message: `Failed to load whitelist: ${e.message}`, type: 'error' })
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { load() }, [isCompact])

  const handleAdd = async () => {
    if (!newDomain.trim()) return
    setAdding(true)
    try {
      await addToWhitelist({ domain: newDomain.trim(), entry_type: newType })
      onToast({ message: `"${newDomain.trim()}" added to whitelist`, type: 'success' })
      setNewDomain('')
      await load()
    } catch (e: any) {
      onToast({ message: `Failed to add: ${e.message}`, type: 'error' })
    } finally {
      setAdding(false)
    }
  }

  const handleRemove = async (id: number, domain: string) => {
    setRemoving(id)
    try {
      await removeFromWhitelist(id)
      onToast({ message: `"${domain}" removed and re-added as finding`, type: 'info' })
      
      const idx = entries.findIndex(e => e.id === id)
      const next = entries[idx + 1] || entries[idx - 1]
      setEntries(prev => prev.filter(e => e.id !== id))
      setActiveId(next?.id ?? null)
      setCursorIdx(Math.max(0, Math.min(idx, entries.length - 2)))
    } catch (e: any) {
      onToast({ message: `Failed to remove: ${e.message}`, type: 'error' })
    } finally {
      setRemoving(null)
    }
  }

  const filtered = entries.filter(e => {
    const t = e.type || 'domain'
    const matchType = filterType === 'all' || 
                      t === filterType || 
                      (filterType === 'domain' && t === 'custom_domain')
    const matchSearch = !searchQ || e.value.toLowerCase().includes(searchQ.toLowerCase())
    return matchType && matchSearch
  })

  // Compute per-type counts (respecting current search query but not type filter)
  const countFor = (type: string) => entries.filter(e => {
    const t = e.type || 'domain'
    const matchSearch = !searchQ || e.value.toLowerCase().includes(searchQ.toLowerCase())
    const matchType = type === 'all' ||
                      t === type ||
                      (type === 'domain' && t === 'custom_domain')
    return matchSearch && matchType
  }).length

  const activeEntry = entries.find(e => e.id === activeId) ?? null

  const handleMouseDown = useCallback((e: React.MouseEvent) => {
    e.preventDefault()
    const startX = e.clientX
    const startWidth = splitListRef.current?.getBoundingClientRect().width || 400
    
    const onMouseMove = (moveEvent: MouseEvent) => {
      if (!splitListRef.current) return
      const newWidth = Math.max(300, startWidth + (moveEvent.clientX - startX))
      splitListRef.current.style.setProperty('--list-width', `${newWidth}px`)
    }
    
    const onMouseUp = () => {
      document.removeEventListener('mousemove', onMouseMove)
      document.removeEventListener('mouseup', onMouseUp)
    }
    
    document.addEventListener('mousemove', onMouseMove)
    document.addEventListener('mouseup', onMouseUp)
  }, [])

  // Sync URL
  useEffect(() => { onUrlChange(activeId) }, [activeId])

  // Reset activeId if initialId changes from outside
  useEffect(() => {
    setActiveId(initialId ?? null)
  }, [initialId])

  return (
    <div className={`split-pane ${activeId ? 'has-active' : ''} ${isCompact ? 'is-compact' : ''}`} style={{ height: '100%' }}>
      <div className="split-list" ref={splitListRef}>
        <div className="toolbar">
          <div className="toolbar-row">
            <h2 style={{ fontSize: '16px', fontWeight: 700 }}>Whitelist</h2>
          </div>
          <div className="toolbar-row">
            <input
              className="input input-sm"
              placeholder="Search whitelist..."
              value={searchQ}
              onChange={e => setSearchQ(e.target.value)}
              style={{ flex: 1 }}
            />
          </div>
          <div className="toolbar-row">
            <select
              className="select select-sm"
              style={{ flex: 1 }}
              value={filterType}
              onChange={e => setFilterType(e.target.value)}
            >
            <option value="all">All Entries ({countFor('all')})</option>
            <option value="domain">Domains ({countFor('domain')})</option>
            <option value="hosting">Hosting ({countFor('hosting')})</option>
            <option value="false_positive">False Positives ({countFor('false_positive')})</option>
            </select>
          </div>
          <div className="whitelist-add-wrap">
            <div className="whitelist-add-row">
              <input
                className="input input-sm"
                style={{ flex: 1, minWidth: 0 }}
                placeholder="Add domain..."
                value={newDomain}
                onChange={e => setNewDomain(e.target.value)}
                onKeyDown={e => e.key === 'Enter' && handleAdd()}
              />
              <select 
                className="select select-sm whitelist-add-type"
                value={newType}
                onChange={e => setNewType(e.target.value)}
              >
                <option value="domain">Domain</option>
                <option value="hosting">Hosting</option>
                <option value="false_positive">F.P.</option>
              </select>
              <button className="btn btn-sm btn-primary whitelist-add-btn" onClick={handleAdd} disabled={adding || !newDomain.trim()}>
                {adding ? '...' : '+ Add'}
              </button>
            </div>
          </div>
        </div>

        <div className="finding-list">
          {loading && entries.length === 0 ? (
            <div className="loading-spinner"><div className="spinner" /></div>
          ) : filtered.length === 0 ? (
            <div style={{ padding: 40, textAlign: 'center', color: 'var(--text-muted)', fontSize: '13px' }}>
              No entries found.
            </div>
          ) : (
            filtered.map((entry, i) => (
              <WhitelistRow
                key={entry.id}
                entry={entry}
                isActive={entry.id === activeId}
                isCursor={i === cursorIdx}
                onClick={() => { setActiveId(entry.id); setCursorIdx(i) }}
              />
            ))
          )}
        </div>
      </div>

      <div className="split-resizer" onMouseDown={handleMouseDown} />
      <div className="split-detail">
        {activeEntry ? (
          <WhitelistDetail 
            entry={activeEntry} 
            onRemove={() => handleRemove(activeEntry.id, activeEntry.value)}
            removing={removing === activeEntry.id}
            onClose={isCompact ? () => setActiveId(null) : undefined}
          />
        ) : (
          <div className="finding-detail-empty">
            Select an entry to view details
          </div>
        )}
      </div>
    </div>
  )
}
