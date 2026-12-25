import { act, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { itemFixtureByKey } from '@/mocks/artifacts/fixtures/artifacts.fixtures'
import { projectIds } from '@/mocks/shared/db'
import { useRestoreVersionDialogStore } from '@/modules/artifact/features/restore'
import { renderWithProviders } from '@/test/render'
import { pressButton } from '@/test/steps'

import { DocumentDialogs } from '../DocumentDialogs'

const item = itemFixtureByKey(projectIds.mentor, 'AR-007')

describe('DocumentDialogs', () => {
  it('mounts the restore dialog, which restores the version of its key', async () => {
    renderWithProviders(<DocumentDialogs />)

    act(() => {
      useRestoreVersionDialogStore.getState().openDialog(`item:${item.id}@1`)
    })

    expect(await screen.findByRole('alertdialog')).toHaveTextContent('Restore version 1?')

    await pressButton('Restore')
    await act(async () => {
      await Promise.resolve()
    })
    expect(useRestoreVersionDialogStore.getState().open).toBe(false)
  })
})
