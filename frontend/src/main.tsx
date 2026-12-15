import React from 'react'
import { createRoot } from 'react-dom/client'
import App from './App'
import { GuestWorkspace } from './GuestWorkspace'
import './guest.css'
import './styles.css'
import './release-responsive.css'
import { ErrorBoundary } from './ErrorBoundary'

createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <ErrorBoundary>{new URLSearchParams(window.location.search).get('guest') === '1' ? <GuestWorkspace /> : <App />}</ErrorBoundary>
  </React.StrictMode>,
)
