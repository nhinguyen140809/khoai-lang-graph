import { describe, expect, it } from 'vitest'

import { workflowDefinitionFixture } from '@/mocks/workflow/workflow.fixtures'
import { assertPresent } from '@/shared/lib/guards'

import type { WorkflowDefinition } from '../../definition/workflow-definition.types'
import type { CheckpointNode } from '../../definition/workflow-graph.types'
import { checkpointNodes, reviewableCheckpoints } from '../checkpoints.utils'

function checkpoint(id: string, purpose: CheckpointNode['purpose']): CheckpointNode {
  return {
    id,
    kind: 'checkpoint',
    label: id,
    title: `Title of ${id}`,
    stage: 'review',
    purpose,
    prompt: `Prompt of ${id}`,
    review_artifact_kinds: [],
    options: [],
    questions: [],
    agent_questions: false,
  }
}

const agent = assertPresent(
  workflowDefinitionFixture.nodes.find((node) => node.kind === 'agent'),
  'The workflow definition has an agent.',
)

// A definition of its own, so that the tests follow the rules of the helpers and not the
// checkpoints that the current workflow happens to have.
const definition: WorkflowDefinition = {
  ...workflowDefinitionFixture,
  nodes: [
    checkpoint('ask_plan', 'ask'),
    agent,
    checkpoint('review_plan', 'review'),
    checkpoint('review_spec', 'review'),
  ],
}

describe('reviewableCheckpoints', () => {
  it('names each review checkpoint by its title and describes it by its prompt', () => {
    expect(reviewableCheckpoints(definition)).toEqual([
      { id: 'review_plan', title: 'Title of review_plan', description: 'Prompt of review_plan' },
      { id: 'review_spec', title: 'Title of review_spec', description: 'Prompt of review_spec' },
    ])
  })
})

describe('checkpointNodes', () => {
  it('lists the checkpoints in the order of the definition, without the other nodes', () => {
    expect(checkpointNodes(definition).map(({ id }) => id)).toEqual([
      'ask_plan',
      'review_plan',
      'review_spec',
    ])
  })
})
