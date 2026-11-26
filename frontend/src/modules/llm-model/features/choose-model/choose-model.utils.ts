import type { ModelSetting, ReplaceModelSettingsBody } from '@/modules/llm-model/entities'

/**
 * The model settings with the model of one role chosen: the settings of the other roles as they
 * are, and the one of the role set to the model, with the temperature the role already had, or
 * left out when the role goes back to the model of the server (`modelId` null).
 */
export function modelSettingsChoosing(
  settings: readonly ModelSetting[],
  role: string,
  modelId: string | null,
): ReplaceModelSettingsBody {
  const items = settings
    .filter((setting) => setting.agent_role !== role)
    .map(({ agent_role, model_id, temperature }) => ({ agent_role, model_id, temperature }))
  if (modelId === null) return { items }

  const temperature = settings.find((setting) => setting.agent_role === role)?.temperature ?? null
  return { items: [...items, { agent_role: role, model_id: modelId, temperature }] }
}
