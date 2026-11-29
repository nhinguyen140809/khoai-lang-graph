import { screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { buildRun } from '@/mocks/runs/fixtures/runs.fixtures'
import { useRunSettingsDialogStore } from '@/modules/activity/features/choose-run-settings'
import { StopRunButton } from '@/modules/run/features/stop'
import { renderWithProviders } from '@/test/render'
import { findConfirmDialog, pressButton } from '@/test/steps'

import { ActivityDialogs } from '../ActivityDialogs'

const runningRun = buildRun({
  id: 'r1',
  thread_id: 't1',
  project_id: 'p1',
  number: 1,
  status: 'running',
})

describe('ActivityDialogs', () => {
  it('opens the run settings dialog from its store', async () => {
    renderWithProviders(<ActivityDialogs />)

    useRunSettingsDialogStore.getState().openDialog('t1')

    expect(await screen.findByRole('dialog')).toHaveAttribute('data-size', 'xl')
  })

  it('asks before the Stop of a run stops it', async () => {
    renderWithProviders(
      <>
        <StopRunButton run={runningRun} />
        <ActivityDialogs />
      </>,
    )

    await pressButton('Stop')

    expect(await findConfirmDialog('Stop the run?')).toBeInTheDocument()
  })
})
