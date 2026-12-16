import { screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { renderWithProviders } from '@/test/render'
import { expectNoText, expectText } from '@/test/steps'

import { revisionSchema } from '../../../revisions/revisions.types'
import { VersionItem } from '../VersionItem'

const revision = revisionSchema.parse({
  version: 2,
  change_reason: 'rework',
  changed_by: {
    actor: 'agent',
    agent_role: 'requirement_engineer',
    user_id: null,
    run_id: null,
    step_id: null,
  },
  created_at: '2026-11-30T10:00:00Z',
  content: {},
})

describe('VersionItem', () => {
  it('says which words of the user led to the version, and in which items', () => {
    const answer = { run_id: 'run', request: 'A-1-1', words: 'Keep it for 1 month.' }
    renderWithProviders(
      <VersionItem
        revision={{ ...revision, answers: [{ ...answer, items: ['REQ-001', 'REQ-004'] }] }}
        isSelected
      />,
    )

    expect(screen.getByTitle('Keep it for 1 month.')).toHaveTextContent(
      'From what you asked, in REQ-001, REQ-004: Keep it for 1 month.',
    )
  })

  it('adds nothing to a version that no words are kept with', () => {
    renderWithProviders(<VersionItem revision={revision} isSelected />)

    expectNoText(/From what you asked/)
  })
  it.each([
    [null, 'EP-001', 'Put under EP-001'],
    ['EP-001', 'EP-002', 'Moved from EP-001 to EP-002'],
    ['EP-002', null, 'Taken out of EP-002'],
  ])('says that the version moved the item from %s to %s', async (from_key, to_key, words) => {
    renderWithProviders(
      <VersionItem revision={{ ...revision, moved: { from_key, to_key } }} isSelected />,
    )

    await expectText(words)
  })
})
