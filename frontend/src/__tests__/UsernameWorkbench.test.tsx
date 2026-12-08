import { describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { UsernameWorkbenchPage } from '../pages/UsernameWorkbenchPage'

function renderPage() {
  return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}><UsernameWorkbenchPage /></QueryClientProvider>)
}

describe('Username workbench', () => {
  it('requests bounded candidates and labels them honestly as unchecked', async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true, status: 200, headers: new Headers({ 'content-type': 'application/json' }),
      json: async () => ({
        seed: 'randomname', normalized_tokens: ['random', 'name'], generated_count: 1, limit: 60,
        lookup_performed: false, notice: 'Candidates only', platforms: [{ id: 'github', name: 'GitHub' }],
        candidates: [{ candidate: 'randomname', rank: 1, similarity_score: 1, score_note: 'Not identity confidence', reasons: ['Original seed'], status: 'not_checked', platforms: [{ id: 'github', name: 'GitHub', compatible: true, profile_url: 'https://github.com/randomname', status: 'not_checked' }] }],
      }),
    })
    vi.stubGlobal('fetch', fetchMock)
    renderPage()
    fireEvent.change(screen.getByPlaceholderText('e.g. random_name_dev'), { target: { value: 'randomname' } })
    fireEvent.click(screen.getByRole('button', { name: /Generate candidates/i }))
    expect((await screen.findAllByText('randomname')).length).toBeGreaterThanOrEqual(1)
    expect(screen.getAllByText(/Not checked/i).length).toBeGreaterThan(0)
    expect(screen.getByText(/Similarity is a review priority, not an identity score/i)).toBeInTheDocument()
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith('/api/v1/usernames/variants', expect.objectContaining({ method: 'POST' })))
  })
})
