import { defineConfig } from '@playwright/test'

function requireOrigin(key: string): string {
  const value = process.env[key]
  if (!value) throw new Error(`Set ${key} to the dedicated Preview or test API origin.`)
  const url = new URL(value)
  if (url.username || url.password || url.pathname !== '/' || url.search || url.hash) {
    throw new Error(`${key} must be an origin, without credentials, path, query, or fragment.`)
  }
  const local = process.env.ARGUS_PREVIEW_LOCAL === '1' && url.hostname === '127.0.0.1'
  if (url.protocol !== 'https:' && !(local && url.protocol === 'http:')) {
    throw new Error(`${key} must use HTTPS outside an explicit loopback test.`)
  }
  return url.origin
}

const previewOrigin = requireOrigin('ARGUS_PREVIEW_URL')
const apiOrigin = requireOrigin('ARGUS_PREVIEW_API_ORIGIN')
if (process.env.ARGUS_PREVIEW_TEST_DATABASE !== 'isolated') {
  throw new Error('Confirm a disposable backend database with ARGUS_PREVIEW_TEST_DATABASE=isolated. Never run on production.')
}
const bypass = process.env.VERCEL_AUTOMATION_BYPASS_SECRET
const chrome = process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH

export default defineConfig({
  testDir: './preview',
  timeout: 60_000,
  workers: 1,
  retries: 0,
  use: {
    baseURL: previewOrigin,
    serviceWorkers: 'block',
    // No traces, videos, screenshots, or network logs containing the Preview bypass secret.
    trace: 'off',
    video: 'off',
    screenshot: 'off',
    launchOptions: chrome ? { executablePath: chrome } : undefined,
  },
  metadata: { previewOrigin, apiOrigin, protectedPreview: Boolean(bypass) },
})
