import { expect, test } from '@playwright/test'
import { randomBytes, randomUUID } from 'node:crypto'

test('Preview web auth: guest, ownership transfer, sign-out and sign-in', async ({ context, page, baseURL }, info) => {
  const apiOrigin = info.config.metadata.apiOrigin as string
  if (!baseURL) throw new Error('Preview base URL missing')
  const bypass = process.env.VERCEL_AUTOMATION_BYPASS_SECRET
  const blockedRequests: string[] = []
  const allowedPosts = new Set([
    '/api/v1/auth/guest',
    '/api/v1/auth/guest/convert',
    '/api/v1/auth/logout',
    '/api/v1/auth/login',
    '/api/v1/auth/refresh',
    '/api/v1/investigations',
  ])
  // Install before navigation so a Preview built with a production VITE_API_BASE
  // cannot create accounts or write records on the wrong backend.
  await context.route('**/*', async (route) => {
    const url = new URL(route.request().url())
    const isApi = url.pathname === '/api' || url.pathname.startsWith('/api/')
    const method = route.request().method()
    const write = !['GET', 'HEAD', 'OPTIONS'].includes(method)
    if ((isApi && url.origin !== apiOrigin) ||
        (write && !(url.origin === apiOrigin && method === 'POST' && allowedPosts.has(url.pathname)))) {
      blockedRequests.push(`${method} ${url.origin}`)
      await route.abort()
      return
    }
    await route.fallback()
  })

  if (bypass) {
    // Bootstrap a first-party deployment-protection cookie. Never forward the
    // bypass header to the API or follow a bootstrap redirect with that header.
    const authorize = await context.request.get(new URL('/', baseURL).toString(), {
      headers: {
        'x-vercel-protection-bypass': bypass,
        'x-vercel-set-bypass-cookie': 'true',
      },
      maxRedirects: 0,
    })
    expect(authorize.status(), 'Vercel rejected the automation bypass').toBeLessThan(400)
  }

  const run = randomUUID()
  const email = `argus-preview-${run}@example.test`
  const password = `Smoke9-${randomBytes(18).toString('hex')}`
  const title = `Preview workspace ${run}`

  try {
    const authStatus = page.waitForResponse((response) =>
      new URL(response.url()).origin === apiOrigin &&
      new URL(response.url()).pathname === '/api/v1/auth/status', { timeout: 15_000 })
    await page.goto('/')
    const status = await authStatus
    expect(status.ok()).toBe(true)
    const flags = await status.json()
    expect(flags.guest_enabled).toBe(true)
    expect(flags.registration_open).toBe(true)

    await page.getByRole('button', { name: /Continue as Guest/i }).click()
    await expect(page.getByRole('heading', { name: /Intelligence overview/i })).toBeVisible()
    await expect(page.getByText(/Guest workspace/i).first()).toBeVisible()

    await page.getByRole('link', { name: /New investigation/i }).click()
    const workspace = page.locator('.modal-card')
    await workspace.getByPlaceholder(/Example: Target footprint/i).fill(title)
    await workspace.getByLabel(/Target type/i).selectOption('domain')
    await workspace.getByLabel(/Target value/i).fill('example.com')
    await workspace.getByLabel(/Start adaptive OSINT collection/i).uncheck()
    const createResponse = page.waitForResponse((response) =>
      new URL(response.url()).origin === apiOrigin &&
      new URL(response.url()).pathname === '/api/v1/investigations' &&
      response.request().method() === 'POST')
    await workspace.getByRole('button', { name: 'Create workspace' }).click()
    const created = await createResponse
    expect(created.ok()).toBe(true)
    const { id } = await created.json()
    expect(Number.isInteger(id)).toBe(true)
    await expect(page.getByRole('heading', { name: title })).toBeVisible()

    await page.getByRole('button', { name: /Save to Account/i }).click()
    const dialog = page.getByRole('dialog')
    await dialog.getByPlaceholder('Lead Analyst').fill('Preview User')
    await dialog.getByPlaceholder('analyst@organization.com').fill(email)
    await dialog.getByPlaceholder(/At least 12 characters/i).fill(password)
    await dialog.getByPlaceholder(/Re-enter password/i).fill(password)
    await dialog.getByRole('button', { name: /Create account & transfer/i }).click()
    await expect(dialog).toBeHidden()
    await expect(page.getByRole('button', { name: /Save to Account/i })).toBeHidden()

    // Observe the actual sign-out request, not just the UI clearing local state.
    await page.getByRole('link', { name: 'Settings', exact: true }).click()
    const logoutResponse = page.waitForResponse((response) =>
      new URL(response.url()).origin === apiOrigin &&
      new URL(response.url()).pathname === '/api/v1/auth/logout')
    await page.getByRole('button', { name: /Sign out/i }).click()
    expect((await logoutResponse).ok()).toBe(true)
    await expect(page.getByRole('button', { name: /Continue as Guest/i })).toBeVisible()
    const loginResponse = page.waitForResponse((response) =>
      new URL(response.url()).origin === apiOrigin &&
      new URL(response.url()).pathname === '/api/v1/auth/login')
    await page.getByPlaceholder(/argus or analyst/i).fill(email)
    await page.getByPlaceholder('Your password').fill(password)
    await page.getByRole('button', { name: /^Sign In$/i }).click()
    await expect(page.getByRole('heading', { name: /Intelligence overview/i })).toBeVisible()
    await page.getByRole('link', { name: 'Investigations', exact: true }).click()
    await page.locator(`a[href="/investigations/${id}"]:visible`).filter({ hasText: title }).first().click()
    await expect(page.getByRole('heading', { name: title, exact: true })).toBeVisible()

    // Real browser fetch exercises secure/SameSite cookie and CORS policy.
    // Run after UI assertions since rotating cookies changes the app's CSRF token.
    const login = await loginResponse
    expect(login.ok()).toBe(true)
    const { csrf_token } = await login.json()
    expect(typeof csrf_token).toBe('string')
    const refreshStatus = await page.evaluate(async ({ origin, csrf }) => {
      const result = await fetch(new URL('/api/v1/auth/refresh', origin), {
        method: 'POST',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json', 'X-ARGUS-CSRF': csrf },
        body: JSON.stringify({ client_type: 'web' }),
      })
      return result.status
    }, { origin: apiOrigin, csrf: csrf_token as string })
    expect(refreshStatus, 'Web refresh cookie is missing or rejected. Verify same-site HTTPS or a same-origin API proxy.').toBe(200)

  } finally {
    expect(blockedRequests, 'Preview blocked a request to an unexpected API or attempted an unexpected write. Check VITE_API_BASE.').toEqual([])
  }
})
