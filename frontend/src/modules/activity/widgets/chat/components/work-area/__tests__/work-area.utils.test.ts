import { describe, expect, it } from 'vitest'

import { messageFixtures } from '@/mocks/messages/messages.fixtures'
import { IdPrefix, mockId } from '@/mocks/shared/db'
import { workflowDefinitionFixture } from '@/mocks/workflow/workflow.fixtures'
import type { LatestStepNote } from '@/modules/activity/entities'

import {
  agentsOf,
  currentAgentOf,
  lastAgentWordOf,
  modelSummaryOf,
  newestNewsOf,
  railFitOf,
  workAddressOf,
} from '../work-area.utils'
import {
  agents,
  currentAgentCases,
  modelSummaryCases,
  railFitCases,
  stages,
} from './work-area.utils.data'

describe('workAddressOf', () => {
  it('sets the parameter for the playground on the address of the page', () => {
    expect(workAddressOf('/projects/p1', new URLSearchParams(), 'playground')).toBe(
      '/projects/p1?work=playground',
    )
  })

  it('keeps the other parameters of the page in the address of either mode', () => {
    const params = new URLSearchParams('reader=documents&item=i1')
    expect(workAddressOf('/projects/p1', params, 'playground')).toBe(
      '/projects/p1?reader=documents&item=i1&work=playground',
    )
  })

  it('leaves the parameter out for the chat, and takes it away from the playground', () => {
    const params = new URLSearchParams('reader=documents&work=playground')
    expect(workAddressOf('/projects/p1', params, 'chat')).toBe('/projects/p1?reader=documents')
  })
})

describe('lastAgentWordOf', () => {
  it('takes the last word of an agent, past the messages of the user after it', () => {
    const word = lastAgentWordOf(messageFixtures)
    expect(word?.id).toBe(mockId(IdPrefix.Message, 8))
    expect(word?.agent_role).toBe('analyst')
  })

  it('gives nothing while no agent has spoken', () => {
    expect(lastAgentWordOf(messageFixtures.filter(({ author }) => author === 'user'))).toBeNull()
  })
})

describe('newestNewsOf', () => {
  const word = lastAgentWordOf(messageFixtures)
  const note: LatestStepNote = {
    note: { kind: 'doing', tool: null, text: 'Comparing.', created_at: '2026-10-06T08:42:00Z' },
    isInProgress: false,
  }
  const older: LatestStepNote = {
    note: { kind: 'doing', tool: null, text: 'Reading.', created_at: '2026-10-06T08:39:00Z' },
    isInProgress: false,
  }

  it('takes whichever was said later, the word or the note', () => {
    expect(newestNewsOf(word, older)).toEqual({ kind: 'word', message: word })
    expect(newestNewsOf(word, note)).toEqual({ kind: 'note', note })
  })

  it('gives nothing while the run has said nothing', () => {
    expect(newestNewsOf(null, null)).toBeNull()
  })
})

describe('agentsOf', () => {
  it('gives the agent nodes of a workflow with the names of their roles and stages', () => {
    const found = agentsOf(workflowDefinitionFixture)

    expect(found.find(({ role }) => role === 'analyst')).toMatchObject({ label: 'Analyst' })
    expect(found.every(({ stageTitle }) => stageTitle !== '')).toBe(true)
  })
})

describe('currentAgentOf', () => {
  it.each(currentAgentCases)('$name', ({ run, stageKey, role }) => {
    expect(currentAgentOf({ run, stages, stageKey, agents })?.role).toBe(role)
  })
})

describe('railFitOf', () => {
  it.each(railFitCases)('$name', ({ viewportHeight, top, length, fit }) => {
    expect(railFitOf({ viewportHeight, top, length })).toEqual(fit)
  })
})

describe('modelSummaryOf', () => {
  it.each(modelSummaryCases)('says "$summary" when $name', ({ model, summary }) => {
    expect(modelSummaryOf(model)).toBe(summary)
  })
})
