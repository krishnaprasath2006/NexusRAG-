import { api, type User } from './api'

// Remove the one-time grant from the address bar before any asynchronous work.
// A module-level promise prevents React StrictMode from exchanging it twice.
const hash = new URLSearchParams(window.location.hash.slice(1))
const grant = hash.get('workspace')
const setup = hash.get('setup') ?? ''
export const setupCode = /^[A-F0-9]{6}-[A-F0-9]{6}$/.test(setup) ? setup : ''
if (grant || setup) window.history.replaceState(window.history.state, '', window.location.pathname + (window.location.search === '?desktop=1' ? '' : window.location.search))
let exchange: Promise<{ user: User; open_account_setup?: boolean }> | undefined

export function consumeLocalLaunch(): Promise<{ user: User; open_account_setup?: boolean }> | undefined {
  if (!grant) return undefined
  exchange ??= api<{ user: User; open_account_setup?: boolean }>('/auth/local-launch', { method: 'POST', body: { grant } }).then(result => {
    if (result.open_account_setup) window.location.replace('/?account=1')
    return result
  })
  return exchange
}
