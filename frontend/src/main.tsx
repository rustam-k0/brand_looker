import { createRoot } from 'react-dom/client'
import './styles.css'
import App from './App'

// Clear stale persisted filters — findings/cases should always load all data by default
localStorage.removeItem('triage-filters')

createRoot(document.getElementById('root')!).render(
  <App />,
)
