import { describe, expect, it } from 'vitest'

import { workflowDefinitionFixture } from '@/mocks/workflow/workflow.fixtures'

import {
  agentsOf,
  currentAgentOf,
  modelSummaryOf,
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
