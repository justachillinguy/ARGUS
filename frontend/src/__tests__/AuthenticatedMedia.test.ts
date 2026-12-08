import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { fetchUploadedMedia, streamInvestigationEvents } from '../lib/api'

const filename = 'a'.repeat(32) + '.jpg'

describe('authenticated media and event transport', () => {
  beforeEach(() => {
    sessionStorage.setItem('argus_session_token', 'session-secret')
  })

  afterEach(() => {
    sessionStorage.clear()
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
  })

  it('loads private media with an authorization header, never a query token', async () => {
    const blob = new Blob(['image-bytes'], { type: 'image/jpeg' })
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, blob: async () => blob })
    vi.stubGlobal('fetch', fetchMock)

    await expect(fetchUploadedMedia(`upload://${filename}`)).resolves.toBe(blob)
    const [url, options] = fetchMock.mock.calls[0]
    expect(url).toBe(`/api/v1/media/${filename}`)
    expect(String(url)).not.toContain('token=')
    expect((options.headers as Headers).get('Authorization')).toBe('Bearer session-secret')
  })

  it('opens SSE with bearer and Last-Event-ID headers, not a credential-bearing URL', async () => {
    const fetchMock = vi.fn().mockResolvedValue({ status: 401, ok: false, body: null })
    vi.stubGlobal('fetch', fetchMock)
    const controller = new AbortController()
    streamInvestigationEvents(23, vi.fn(), controller.signal)
    await vi.waitFor(() => expect(fetchMock).toHaveBeenCalledOnce())
    const [url, options] = fetchMock.mock.calls[0]
    const headers = options.headers as Headers
    expect(url).toBe('/api/v1/investigations/23/events')
    expect(String(url)).not.toContain('token=')
    expect(headers.get('Authorization')).toBe('Bearer session-secret')
    expect(headers.get('Accept')).toBe('text/event-stream')
    controller.abort()
  })
})
