import { describe, expect, it } from 'vitest'

import { messageFixtures } from '@/mocks/messages/messages.fixtures'
import { IdPrefix, mockId } from '@/mocks/shared/db'
import { workflowDefinitionFixture } from '@/mocks/workflow/workflow.fixtures'

import {
  agentsOf,
  currentAgentOf,
  lastAgentWordOf,
  modelSummaryOf,
  oneFaceForEachRole,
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
  it('sets the parameter for the chat on the address of the page', () => {
    expect(workAddressOf('/projects/p1', new URLSearchParams(), 'chat')).toBe(
      '/projects/p1?work=chat',
    )
  })

  it('keeps the other parameters of the page in the address of either mode', () => {
    const params = new URLSearchParams('reader=documents&item=i1')
    expect(workAddressOf('/projects/p1', params, 'chat')).toBe(
      '/projects/p1?reader=documents&item=i1&work=chat',
    )
  })

  it('leaves the parameter out for the playground, and takes it away from the chat', () => {
    const params = new URLSearchParams('reader=documents&work=chat')
    expect(workAddressOf('/projects/p1', params, 'playground')).toBe(
      '/projects/p1?reader=documents',
    )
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

describe('agentsOf', () => {
  it('gives the agent nodes of a workflow with the names of their roles and stages', () => {
    const found = agentsOf(workflowDefinitionFixture)

    expect(found.find(({ role }) => role === 'analyst')).toMatchObject({ label: 'Analyst' })
    expect(found.every(({ stageTitle }) => stageTitle !== '')).toBe(true)
  })
})

describe('oneFaceForEachRole', () => {
  it('keeps one face for a role that works at several stages, at the last of them', () => {
    const [first, second] = agents.main
    if (first === undefined || second === undefined) throw new Error('two agents are needed')
    const again = { ...first, stage: 'later', stageTitle: 'Later' }

    expect(oneFaceForEachRole([first, second, again])).toEqual([second, again])
  })
})

describe('currentAgentOf', () => {
  it.each(currentAgentCases)('$name', ({ run, stageKey, workingRole, role }) => {
    expect(currentAgentOf({ run, stages, stageKey, agents, workingRole })?.role).toBe(role)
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
