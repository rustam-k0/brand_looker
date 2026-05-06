import type { View } from '../types'

interface Props {
  view: View
  onNavigate: (view: View) => void
  onRefresh: () => void
}

export default function NavBar({ view, onNavigate, onRefresh }: Props) {
  const handleLogoClick = () => {
    if (view.page === 'dashboard') {
      onRefresh()
    } else {
      onNavigate({ page: 'dashboard' })
    }
  }

  return (
    <nav className="navbar">
      <div 
        className="navbar-brand" 
        onClick={handleLogoClick}
        role="button"
        tabIndex={0}
        style={{ cursor: 'pointer' }}
      >
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
          <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" />
        </svg>
        Brand Looker
      </div>
      <div className="navbar-tabs">
        <button
          className={`nav-tab ${view.page === 'triage' ? 'active' : ''}`}
          onClick={() => onNavigate({ page: 'triage' })}
        >
          Findings
        </button>
        <button
          className={`nav-tab ${view.page === 'cases' ? 'active' : ''}`}
          onClick={() => onNavigate({ page: 'cases' })}
        >
          Cases
        </button>
        <button
          className={`nav-tab ${view.page === 'templates' ? 'active' : ''}`}
          onClick={() => onNavigate({ page: 'templates' })}
        >
          Templates
        </button>
        <button
          className={`nav-tab ${view.page === 'whitelist' ? 'active' : ''}`}
          onClick={() => onNavigate({ page: 'whitelist' })}
        >
          Whitelist
        </button>

      </div>
      <div className="navbar-actions" />
    </nav>
  )
}
