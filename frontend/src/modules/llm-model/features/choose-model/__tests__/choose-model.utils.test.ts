import { describe, expect, it } from 'vitest'

import { modelSettingsChoosing } from '../choose-model.utils'
import { choiceCases } from './choose-model.utils.data'

describe('modelSettingsChoosing', () => {
  it.each(choiceCases)('$name', ({ settings, role, modelId, items }) => {
    expect(modelSettingsChoosing(settings, role, modelId)).toEqual({ items })
  })
})
