import { waitFor } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { renderHookWithProviders } from '@/test/render'

import { useWorkAgents } from '../hooks/useWorkAgents'

describe('useWorkAgents', () => {
  it('gives the agents of the two workflows once their definitions load', async () => {
    const { result } = renderHookWithProviders(() => useWorkAgents())
    expect(result.current).toEqual({ main: [], assistance: [] })

    await waitFor(() => {
      expect(result.current.main.length).toBeGreaterThan(0)
      expect(result.current.assistance.map(({ label }) => label)).toEqual(['Assistant'])
    })
  })
})
