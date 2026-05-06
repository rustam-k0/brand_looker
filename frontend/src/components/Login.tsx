import React, { useState } from 'react'

interface LoginProps {
  onLogin: (key: string) => void
  error?: string
}

export default function Login({ onLogin, error }: LoginProps) {
  const [key, setKey] = useState('')

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    if (key.trim()) {
      onLogin(key.trim())
    }
  }

  return (
    <div className="login-screen">
      <div className="login-card">
        <div className="login-header">
          <div className="login-logo">🛡️</div>
          <h1>Brand Looker</h1>
          <p>Protected Access</p>
        </div>
        
        <form onSubmit={handleSubmit}>
          <div className="form-group">
            <label htmlFor="api-key">API Access Key</label>
            <input
              id="api-key"
              type="password"
              placeholder="Enter your secret key"
              value={key}
              onChange={(e) => setKey(e.target.value)}
              autoFocus
            />
          </div>
          
          {error && <div className="login-error">{error}</div>}
          
          <button type="submit" className="login-button">
            Unlock Dashboard
          </button>
        </form>
        
        <div className="login-footer">
          If you don't have a key, check your server configuration.
        </div>
      </div>
    </div>
  )
}
