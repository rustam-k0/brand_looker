import { useState, useCallback, useEffect, useRef } from 'react'
import type { View, Toast as ToastType } from './types'
import { useStats } from './hooks/useStats'
import { useCases } from './hooks/useCases'
import { useKeyboard, SHORTCUTS } from './hooks/useKeyboard'
import { isCompactLayout } from './hooks/useCompactLayout'
import NavBar from './components/NavBar'
import ToastContainer from './components/Toast'
import Dashboard from './views/Dashboard'
import Triage from './views/Triage'
import Cases from './views/Cases'
import Templates from './views/Templates'
import WhitelistView from './views/Whitelist'
import Login from './components/Login'
import { setClientApiKey, getClientApiKey, setUnauthorizedHandler } from './api/client'

let toastCounter = 0

function viewToPath(view: View): string {
  switch (view.page) {
    case 'dashboard': return '/'
    case 'triage': {
      let path = '/triage'
      if (view.findingId) path += `/${view.findingId}`
      if (view.statusFilter) path += `?status=${view.statusFilter}`
      return path
    }
    case 'cases': return view.caseId ? `/cases/${view.caseId}` : '/cases'
    case 'templates': return '/templates'
    case 'whitelist': {
      let path = '/whitelist'
      if (view.whitelistId) path += `/${view.whitelistId}`
      return path
    }
  }
}

function pathToView(path: string): View {
  const url = new URL(path, window.location.origin)
  const p = url.pathname

  if (p.startsWith('/triage')) {
    const match = p.match(/^\/triage\/(\d+)/)
    const findingId = match ? Number(match[1]) : undefined
    const statusFilter = url.searchParams.get('status') || undefined
    return { page: 'triage', findingId, statusFilter }
  }
  if (p.startsWith('/cases')) {
    const match = p.match(/^\/cases\/(\d+)/)
    const caseId = match ? Number(match[1]) : undefined
    return { page: 'cases', caseId }
  }
  if (p.startsWith('/templates')) {
    return { page: 'templates' }
  }
  if (p.startsWith('/whitelist')) {
    const match = p.match(/^\/whitelist\/(\d+)/)
    const whitelistId = match ? Number(match[1]) : undefined
    return { page: 'whitelist', whitelistId }
  }
  return { page: 'dashboard' }
}

export default function App() {
  const [view, setView] = useState<View>(() => pathToView(window.location.pathname + window.location.search))
  const [toasts, setToasts] = useState<ToastType[]>([])
  const [showShortcuts, setShowShortcuts] = useState(false)
  
  const [authError, setAuthError] = useState<string | undefined>()
  const [isAuthenticated, setIsAuthenticated] = useState(() => !!getClientApiKey())

  const { stats, loading: statsLoading, refresh: refreshStats } = useStats()
  const {
    cases, loading: casesLoading, refresh: refreshCases,
    createCase, updateCase, deleteCase, attachFindings, detachFindings, mergeCases,
  } = useCases()

  const handleLogin = useCallback((key: string) => {
    setClientApiKey(key)
    setIsAuthenticated(true)
    setAuthError(undefined)
    // Small delay to ensure state updates before refresh
    setTimeout(() => {
      refreshStats()
      refreshCases()
    }, 0)
  }, [refreshStats, refreshCases])

  useEffect(() => {
    setUnauthorizedHandler(() => {
      setIsAuthenticated(false)
      setAuthError('Unauthorized: Invalid or expired key')
    })
  }, [])

  const navigate = useCallback((v: View) => {
    setView(v)
    history.pushState(null, '', viewToPath(v))
    if (v.page === 'dashboard' && isAuthenticated) refreshStats()
  }, [refreshStats, isAuthenticated])

  // Silent URL update (use pushState on mobile to allow back button to close detail)
  const silentUrlRef = useRef(viewToPath(view))
  const updateUrl = useCallback((path: string) => {
    if (path !== silentUrlRef.current) {
      const wasDetail = silentUrlRef.current.split('/').length > 2
      const isDetail = path.split('/').length > 2
      
      silentUrlRef.current = path
      
      // If entering detail on mobile, push to history so back button works
      if (isCompactLayout() && isDetail && !wasDetail) {
        history.pushState(null, '', path)
      } else {
        history.replaceState(null, '', path)
      }
    }
  }, [])

  // Handle browser back/forward
  useEffect(() => {
    const onPopState = () => {
      const v = pathToView(window.location.pathname + window.location.search)
      setView(v)
      silentUrlRef.current = viewToPath(v)
    }
    window.addEventListener('popstate', onPopState)
    return () => window.removeEventListener('popstate', onPopState)
  }, [])

  const addToast = useCallback((t: Omit<ToastType, 'id'>) => {
    const id = String(++toastCounter)
    setToasts(prev => [...prev, { ...t, id }])
  }, [])

  const dismissToast = useCallback((id: string) => {
    setToasts(prev => prev.filter(t => t.id !== id))
  }, [])

  const handleCaseCreated = useCallback(async (name: string, findingIds: number[]) => {
    const created = await createCase(name, undefined, findingIds)
    refreshStats()
    return created
  }, [createCase, refreshStats])

  const handleAttachToCase = useCallback(async (caseId: number, findingIds: number[]) => {
    await attachFindings(caseId, findingIds)
    refreshStats()
  }, [attachFindings, refreshStats])

  // Global keyboard: ? for shortcuts overlay
  useKeyboard({
    '?': () => setShowShortcuts(s => !s),
  }, !showShortcuts && isAuthenticated)

  if (!isAuthenticated) {
    return <Login onLogin={handleLogin} error={authError} />
  }

  return (
    <div className="app">
      <NavBar 
        view={view} 
        onNavigate={navigate} 
        onRefresh={refreshStats}
      />

      <div className="app-content">
        {view.page === 'dashboard' && (
          <Dashboard stats={stats} loading={statsLoading} onNavigate={navigate} onRefresh={refreshStats} />
        )}

        {view.page === 'triage' && (
          <Triage
            key={`triage-${view.statusFilter ?? 'all'}`}
            initialFilters={view.statusFilter ? { status: view.statusFilter } : undefined}
            initialFindingId={view.findingId}
            cases={cases}
            stats={stats}
            onCaseCreated={handleCaseCreated}
            onAttachToCase={handleAttachToCase}
            onToast={addToast}
            refreshCases={refreshCases}
            onUrlChange={(findingId) => {
              updateUrl(findingId ? `/triage/${findingId}` : '/triage')
            }}
          />
        )}

        {view.page === 'cases' && (
          <Cases
            cases={cases}
            initialCaseId={view.caseId}
            loading={casesLoading}
            onCreateCase={createCase}
            onUpdateCase={updateCase}
            onDeleteCase={deleteCase}
            onDetachFindings={detachFindings}
            onMergeCases={mergeCases}
            onNavigate={navigate}
            onToast={addToast}
            refreshCases={refreshCases}
            onUrlChange={(caseId) => {
              updateUrl(caseId ? `/cases/${caseId}` : '/cases')
            }}
          />
        )}

        {view.page === 'templates' && (
          <Templates onToast={addToast} />
        )}

        {view.page === 'whitelist' && (
          <WhitelistView 
            onToast={addToast} 
            initialId={view.whitelistId}
            onUrlChange={(id) => {
              updateUrl(id ? `/whitelist/${id}` : '/whitelist')
            }}
          />
        )}
      </div>

      <ToastContainer toasts={toasts} onDismiss={dismissToast} />

      {showShortcuts && (
        <div className="shortcuts-overlay" onClick={() => setShowShortcuts(false)}>
          <div className="shortcuts-card" onClick={(e) => e.stopPropagation()}>
            <div className="shortcuts-title">Keyboard Shortcuts</div>
            {SHORTCUTS.map(s => (
              <div className="shortcut-row" key={s.key}>
                <span className="shortcut-desc">{s.desc}</span>
                <span className="kbd">{s.key}</span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}
