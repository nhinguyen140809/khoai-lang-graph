'use client'

import { ChooseRunSettingsDialog } from '@/modules/activity/features/choose-run-settings'
import { StopRunDialog } from '@/modules/run/features/stop'

/**
 * The dialogs of the activity, mounted once by the layout of a project: the settings of a run, and
 * the question before a run stops, which the Stop of the prompt, of the status bar and of the
 * command palette open.
 */
export function ActivityDialogs() {
  return (
    <>
      <ChooseRunSettingsDialog />
      <StopRunDialog />
    </>
  )
}
