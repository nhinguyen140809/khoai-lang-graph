import { useQuery } from '@tanstack/react-query'

import type { HookQueryOptions } from '@/shared/api/query-client'

import { modelSettingsQuery } from '../model-settings.queries'

/**
 * The model that the user chose for each agent role. The save of the settings invalidates
 * `modelSettingKeys.all()`.
 */
export function useModelSettings({ isEnabled = true }: HookQueryOptions = {}) {
  return useQuery({ ...modelSettingsQuery(), enabled: isEnabled })
}
