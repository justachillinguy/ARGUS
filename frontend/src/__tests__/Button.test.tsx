import { describe, expect, it } from 'vitest'
import { render, screen } from '@testing-library/react'
import { Button } from '../components/ui/Button'

describe('Button', () => {
  it('renders its label and disabled state', () => {
    render(<Button disabled>Run collection</Button>)
    const button = screen.getByRole('button', { name: 'Run collection' })
    expect(button).toBeDisabled()
  })
})
