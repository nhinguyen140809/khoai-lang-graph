'use client'

import { useModels, useModelSettings } from '@/modules/llm-model/entities'
import { useChooseModel } from '@/modules/llm-model/features/choose-model'

import type { AgentModelChoice } from '../work-area.types'

/** The model of one agent role: what is chosen for it, what it may take, and the way to choose. */
export function useAgentModelChoice(role: string): AgentModelChoice {
  const settings = useModelSettings()
  const models = useModels()
  const chooseModel = useChooseModel()

  if (settings.isError || models.isError) {
    return {
      state: 'error',
      retry: () => {
        void settings.refetch()
        void models.refetch()
      },
    }
  }
  if (settings.data === undefined || models.data === undefined) return { state: 'pending' }

  const chosenId = settings.data.find((setting) => setting.agent_role === role)?.model_id ?? null
  return {
    state: 'success',
    chosenId,
    // The chosen model is named even when the role may not take it anymore.
    chosenName: models.data.find((entry) => entry.model_id === chosenId)?.display_name ?? chosenId,
    options: models.data.filter((entry) => entry.allowed_roles.includes(role)),
    choose: (modelId) => {
      chooseModel.mutate({ role, modelId })
    },
  }
}
