'use client'

import { useMutation, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'

import {
  modelSettingKeys,
  modelSettingsQuery,
  replaceModelSettings,
} from '@/modules/llm-model/entities'
import { errorMessageOf } from '@/shared/api/error'

import { chooseModelMessages } from './choose-model.constants'
import { modelSettingsChoosing } from './choose-model.utils'

/**
 * Chooses the model that an agent role runs on, saving it among the model settings of the user.
 * The settings are one list that a save replaces, so a save is built on the whole list: it is
 * loaded first when the cache does not hold it, and nothing is saved when it cannot be loaded.
 * Saves run one after another, each built on what the one before it saved, so that choices made
 * in a row all stay. What the save answers is the list as it is now, which goes straight into the
 * cache. A toast says that it saved; a failure shows as a toast, and `mutateAsync` rejects.
 */
export function useChooseModel() {
  const queryClient = useQueryClient()

  return useMutation({
    scope: { id: 'choose-model' },
    mutationFn: async ({ role, modelId }: { role: string; modelId: string | null }) => {
      // What the cache holds is taken as it is; the list is loaded only when it holds none.
      const settings = await queryClient.query({ ...modelSettingsQuery(), staleTime: 'static' })
      return replaceModelSettings(modelSettingsChoosing(settings, role, modelId))
    },
    onSuccess: (saved) => {
      queryClient.setQueryData(modelSettingKeys.list(), saved)
      toast.success(chooseModelMessages.saved)
    },
    onError: (error) => {
      toast.error(errorMessageOf(error))
    },
  })
}
