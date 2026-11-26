import { queryOptions } from '@tanstack/react-query'

import { listModelSettings } from './model-settings.api'
import { modelSettingKeys } from './model-settings.keys'

/** The query of the model settings of the user: the model chosen for each agent role. */
export function modelSettingsQuery() {
  return queryOptions({ queryKey: modelSettingKeys.list(), queryFn: listModelSettings })
}
