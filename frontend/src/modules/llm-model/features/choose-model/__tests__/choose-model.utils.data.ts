import type { ModelSetting } from '@/modules/llm-model/entities'

/** A setting of one role, as the server gives it. */
const buildModelSetting = (
  agent_role: string,
  model_id: string,
  temperature: number | null,
): ModelSetting => ({
  id: `setting-${agent_role}`,
  user_id: 'u1',
  agent_role,
  model_id,
  temperature,
  created_at: '2026-10-01T00:00:00Z',
  updated_at: '2026-10-01T00:00:00Z',
})

const analyst = buildModelSetting('analyst', 'opus', 0.2)
const planner = buildModelSetting('planner', 'haiku', null)

export const choiceCases = [
  {
    name: 'adds a role that had no model, and keeps the others',
    settings: [analyst],
    role: 'planner',
    modelId: 'haiku',
    items: [
      { agent_role: 'analyst', model_id: 'opus', temperature: 0.2 },
      { agent_role: 'planner', model_id: 'haiku', temperature: null },
    ],
  },
  {
    name: 'changes the model of a role, which keeps its temperature',
    settings: [analyst, planner],
    role: 'analyst',
    modelId: 'sonnet',
    items: [
      { agent_role: 'planner', model_id: 'haiku', temperature: null },
      { agent_role: 'analyst', model_id: 'sonnet', temperature: 0.2 },
    ],
  },
  {
    name: 'leaves out a role that goes back to the model of the server',
    settings: [analyst, planner],
    role: 'analyst',
    modelId: null,
    items: [{ agent_role: 'planner', model_id: 'haiku', temperature: null }],
  },
]
