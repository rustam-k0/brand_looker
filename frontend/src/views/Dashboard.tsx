import { useState, useEffect, useRef } from 'react'
import type { StatsResponse, View } from '../types'
import { triggerScan, stopScan, getScanStatus } from '../api/client'

interface Props {
  stats: StatsResponse | null
  loading: boolean
  onNavigate: (view: View) => void
  onRefresh: () => void
}

const STATUS_COLORS: Record<string, string> = {
  new: 'var(--status-new)',
  reviewed: 'var(--status-reviewed)',
  confirmed: 'var(--status-confirmed)',
  false_positive: 'var(--status-false-positive)',
  resolved: 'var(--status-resolved)',
}

const THREAT_COLORS: Record<string, string> = {
  critical: 'var(--threat-critical)',
  high: 'var(--threat-high)',
  medium: 'var(--threat-medium)',
  low: 'var(--threat-low)',
}

const SOURCE_LABELS: Record<string, string> = {
  certificate_transparency: 'CT Logs',
  domain_typosquatting: 'Typosquat',
  google_search: 'Google Search',
  urlscan: 'URLScan',
  github: 'GitHub',
  google_play: 'Play Store',
  app_store: 'App Store',
  telegram: 'Telegram',
  manual: 'Manual',
}

export default function Dashboard({ stats, loading, onNavigate, onRefresh }: Props) {
  const [scanning, setScanning] = useState(false)
  const [stopping, setStopping] = useState(false)
  const isRunningRef = useRef(false)

  // Robust polling for scan status
  useEffect(() => {
    let poll: any = null
    
    const checkStatus = async () => {
      try {
        const res = await getScanStatus()
        const { status, last_new, error } = res
        
        if (status === 'running') {
          isRunningRef.current = true
          setScanning(true)
        } else if (status === 'idle') {
          setScanning(false)
          setStopping(false)
          
          if (isRunningRef.current) {
            isRunningRef.current = false
            onRefresh()
            
            if (error === 'Cancelled by user') {
              console.log('Scan was cancelled by user')
            } else {
              const countStr = last_new !== undefined ? ` Found ${last_new} new findings.` : ''
              alert(`Global Scan completed successfully!${countStr}`)
            }
          }
        }
      } catch (e) {
        console.error('Status check error:', e)
      }
    }

    // Initial check
    checkStatus()

    // Poll every 5 seconds
    poll = setInterval(checkStatus, 5000)
    
    return () => {
      if (poll) clearInterval(poll)
    }
  }, [onRefresh])

  const handleScan = async () => {
    if (scanning) return
    try {
      const res = (await triggerScan()) as any
      if (res.status === 'started') {
        setScanning(true)
        // Polling will handle the rest
      } else if (res.status === 'already_running') {
        setScanning(true)
        alert('A scan is already running in the background.')
      }
    } catch (err: any) {
      console.error('Scan failed:', err)
      alert(`Scan failed to start: ${err.message}`)
    }
  }

  const handleStopScan = async () => {
    if (stopping) return
    try {
      setStopping(true)
      const res = (await stopScan()) as any
      if (res.status === 'stopping') {
        // Status polling will eventually set scanning=false
      }
    } catch (err: any) {
      console.error('Stop scan failed:', err)
      alert(`Failed to stop scan: ${err.message}`)
      setStopping(false)
    }
  }

  if (loading || !stats) {
    return (
      <div className="dashboard">
        <div className="loading-spinner"><div className="spinner" />Loading stats...</div>
      </div>
    )
  }

  const newCount = stats.by_status['new'] || 0
  const confirmedCount = stats.by_status['confirmed'] || 0
  const criticalCount = stats.by_threat_level['critical'] || 0
  const maxStatus = Math.max(...Object.values(stats.by_status), 1)
  const maxSource = Math.max(...Object.values(stats.by_source), 1)
  const maxThreat = Math.max(...Object.values(stats.by_threat_level), 1)

  return (
    <div className="dashboard">
      <div className="dashboard-header">
        <div className="dashboard-title">Overview</div>
        {scanning ? (
          <button 
            className={`btn btn-danger scan-btn ${stopping ? 'stopping' : 'scanning'}`}
            onClick={handleStopScan}
            disabled={stopping}
          >
            {stopping ? (
              <>
                <span className="spinner-xs" />
                Stopping...
              </>
            ) : (
              <>
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                  <rect x="6" y="6" width="12" height="12"></rect>
                </svg>
                Stop Scanning...
              </>
            )}
          </button>
        ) : (
          <button 
            className="btn btn-primary scan-btn"
            onClick={handleScan}
          >
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <circle cx="11" cy="11" r="8"></circle>
              <line x1="21" y1="21" x2="16.65" y2="16.65"></line>
            </svg>
            Trigger Global Scan
          </button>
        )}
      </div>

      <div className="stat-cards">
        <div className="stat-card" onClick={() => onNavigate({ page: 'triage' })}>
          <div className="stat-card-label">Total Findings</div>
          <div className="stat-card-value">{stats.total_findings}</div>
        </div>
        <div className="stat-card" onClick={() => onNavigate({ page: 'triage', statusFilter: 'new' })}>
          <div className="stat-card-label">Pending Triage</div>
          <div className="stat-card-value accent">{newCount}</div>
        </div>
        <div className="stat-card" onClick={() => onNavigate({ page: 'triage', statusFilter: 'confirmed' })}>
          <div className="stat-card-label">Confirmed Threats</div>
          <div className="stat-card-value danger">{confirmedCount}</div>
        </div>
        <div className="stat-card" onClick={() => onNavigate({ page: 'triage', statusFilter: '' })}>
          <div className="stat-card-label">Critical</div>
          <div className="stat-card-value warning">{criticalCount}</div>
        </div>
      </div>

      <div className="breakdown-grid">
        <div className="breakdown-card">
          <div className="breakdown-title">By Status</div>
          {Object.entries(stats.by_status)
            .sort((a, b) => b[1] - a[1])
            .map(([key, val]) => (
              <div className="breakdown-row" key={key}>
                <span className="breakdown-label">{key === 'false_positive' ? 'False Positive' : key}</span>
                <span className="breakdown-value">{val}</span>
                <div className="breakdown-bar">
                  <div
                    className="breakdown-bar-fill"
                    style={{ width: `${(val / maxStatus) * 100}%`, background: STATUS_COLORS[key] || 'var(--accent)' }}
                  />
                </div>
              </div>
            ))}
        </div>

        <div className="breakdown-card">
          <div className="breakdown-title">By Source</div>
          {Object.entries(stats.by_source)
            .sort((a, b) => b[1] - a[1])
            .map(([key, val]) => (
              <div className="breakdown-row" key={key}>
                <span className="breakdown-label">{SOURCE_LABELS[key] || key}</span>
                <span className="breakdown-value">{val}</span>
                <div className="breakdown-bar">
                  <div
                    className="breakdown-bar-fill"
                    style={{ width: `${(val / maxSource) * 100}%`, background: 'var(--accent)' }}
                  />
                </div>
              </div>
            ))}
        </div>

        <div className="breakdown-card">
          <div className="breakdown-title">By Threat Level</div>
          {['critical', 'high', 'medium', 'low'].map(key => {
            const val = stats.by_threat_level[key] || 0
            if (!val) return null
            return (
              <div className="breakdown-row" key={key}>
                <span className="breakdown-label">{key}</span>
                <span className="breakdown-value">{val}</span>
                <div className="breakdown-bar">
                  <div
                    className="breakdown-bar-fill"
                    style={{ width: `${(val / maxThreat) * 100}%`, background: THREAT_COLORS[key] }}
                  />
                </div>
              </div>
            )
          })}
        </div>
      </div>
    </div>
  )
}
