import { Component, type ReactNode } from 'react'

export class ErrorBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false }
  static getDerivedStateFromError() { return { failed: true } }
  render() {
    if (this.state.failed) return <main className="boot-screen" role="alert"><h1>The page could not be displayed.</h1><p>Your saved documents and conversations remain on this device.</p><button onClick={() => window.location.reload()}>Reload NexusRAG</button></main>
    return this.props.children
  }
}
