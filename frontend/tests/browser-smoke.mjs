// Real Chromium smoke of React + Vite. All API responses are synthetic fixtures.
// Validates app startup, KB creation race, Documents and other navigation.
// Run with a Vite server on 127.0.0.1:5173 and npm playwright installed.
import assert from 'node:assert/strict'
import { chromium } from 'playwright'

let bases = []
let firstListRequest = true
let loggedIn = false
let selectedId = ''
const errors = []
const delay = (ms) => new Promise((resolve) => setTimeout(resolve, ms))
const send = (route, payload, status = 200) =>
  route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(payload) })

const browser = await chromium.launch({ headless: true })
try {
  const page = await browser.newPage()
  page.on('pageerror', (error) => errors.push(error.message))
  await page.route('**/api/v1/**', async (route) => {
    const request = route.request()
    const url = new URL(request.url())
    const path = url.pathname.replace('/api/v1', '')
    const method = request.method()
    if (path === '/auth/csrf') return send(route, { csrf_token: 'synthetic-test-csrf' })
    if (path === '/auth/status') return send(route, { needs_bootstrap: !loggedIn })
    if (path === '/auth/me') return send(route, loggedIn
      ? { user: { id: 'u1', email: 'synthetic@example.test', display_name: 'UI Test', role: 'admin' } }
      : { detail: { message: 'Sign in' } }, loggedIn ? 200 : 401)
    if (path === '/auth/bootstrap' && method === 'POST') {
      loggedIn = true
      return send(route, { user: { id: 'u1', email: 'synthetic@example.test', display_name: 'UI Test', role: 'admin' } }, 201)
    }
    if (path === '/knowledge-bases' && method === 'GET') {
      const snapshot = [...bases]
      if (firstListRequest) {
        firstListRequest = false
        await delay(2200)
      }
      return send(route, snapshot)
    }
    if (path === '/knowledge-bases' && method === 'POST') {
      const body = request.postDataJSON()
      selectedId = 'synthetic-kb-1'
      const item = { id: selectedId, name: body.name, description: body.description ?? '', role: 'owner' }
      bases.unshift(item)
      return send(route, item, 201)
    }
    if (path === '/models/status') return send(route, { connected: false, model: 'mock-qwen', model_available: false, profile: 'lite' })
    if (path === '/evaluations/runs') return send(route, [])
    if (path === '/chat/sessions') return send(route, [])
    if (path.endsWith('/documents') && method === 'GET') return send(route, [])
    if (path.endsWith('/jobs') && method === 'GET') return send(route, [])
    if (path.endsWith('/stats')) return send(route, { documents: 0, chunks: 0, active_jobs: 0 })
    return send(route, { detail: { message: 'Unexpected synthetic API call: ' + method + ' ' + path } }, 404)
  })

  for (let trial = 0; trial < 50; trial++) {
    try { const r = await fetch('http://127.0.0.1:5173/'); if (r.ok) break }
    catch { /* server is starting */ }
    if (trial === 49) throw new Error('Vite did not become ready on localhost:5173')
    await delay(200)
  }
  await page.goto('http://127.0.0.1:5173/')
  await page.getByText('Create your workspace').waitFor({ timeout: 15000 })
  await page.getByText('One-time setup code').waitFor()
  await page.locator('input[name="bootstrap_token"]').fill('ABCDEF-123456')
  await page.locator('input[name="display_name"]').fill('UI Test')
  await page.locator('input[name="email"]').fill('synthetic@example.test')
  await page.locator('input[name="password"]').fill('TestPass8!')
  await page.getByRole('checkbox', { name: 'Show password' }).check()
  assert.equal(await page.locator('input[name="password"]').getAttribute('type'), 'text')
  await page.getByRole('button', { name: 'Create owner account' }).click()
  await page.getByText('Start with a knowledge base').waitFor()
  await page.getByLabel('Name').fill('Engineering Runbooks')
  await page.getByRole('button', { name: 'Create knowledge base' }).click()
  await page.waitForFunction(() => document.querySelector('select[aria-label="Knowledge base"]')?.value === 'synthetic-kb-1')
  await delay(2600) // The original delayed GET /knowledge-bases must not overwrite newly created KB.
  assert.equal(await page.locator('select[aria-label="Knowledge base"]').inputValue(), selectedId)
  assert.equal(await page.locator('.empty-workspace').count(), 0)

  await page.getByRole('button', { name: 'Documents', exact: true }).click()
  await page.getByText('Drop source documents here').waitFor()
  assert.equal(await page.locator('#document-input').count(), 1)

  await page.getByRole('button', { name: 'Ask the archive', exact: true }).click()
  await page.getByLabel('Your question').waitFor()
  await page.getByRole('button', { name: 'Incident desk', exact: true }).click()
  await page.getByText('Describe what happened').waitFor()
  await page.getByRole('button', { name: 'Local settings', exact: true }).click()
  await page.getByText('Local inference').waitFor()

  for (const viewport of [{ width: 768, height: 1024 }, { width: 390, height: 844 }, { width: 320, height: 700 }]) {
    await page.setViewportSize(viewport)
    await page.getByRole('button', { name: 'Documents', exact: true }).click()
    await page.getByText('Drop source documents here').waitFor()
    await page.getByRole('button', { name: 'Ask the archive', exact: true }).click()
    await page.getByLabel('Your question').waitFor()
    await page.locator('button[title="Sign out"]').waitFor({ state: 'visible' })
    if (viewport.width <= 650) {
      const navigationFits = await page.locator('.primary-nav .nav-item').evaluateAll(items =>
        items.every(item => {
          const label = item.querySelector('span')
          const rect = item.getBoundingClientRect()
          return label && label.scrollWidth <= label.clientWidth + 1 &&
            rect.left >= 0 && rect.right <= window.innerWidth + 1
        }))
      assert.equal(navigationFits, true, 'Mobile navigation labels must fit without clipping')
    }
    console.log('PASS: responsive navigation and sign-out visibility at ' + viewport.width + 'px')
  }
  assert.deepEqual(errors, [], 'The React app emitted page errors')
  console.log('PASS: Chromium first-run, stale KB response, Documents, chat, incidents, settings, no JS exceptions')
} finally {
  await browser.close()
}
