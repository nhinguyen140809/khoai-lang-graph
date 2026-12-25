import { screen } from '@testing-library/react'
import { http } from 'msw'
import { describe, expect, it, vi } from 'vitest'

import {
  artifactFixtureByKind,
  itemFixtureByKey,
} from '@/mocks/artifacts/fixtures/artifacts.fixtures'
import { server } from '@/mocks/msw-server.setup'
import { projectIds } from '@/mocks/shared/db'
import { versionConflict } from '@/mocks/shared/http/response'
import { recordChangeMessages } from '@/modules/artifact/entities'
import { apiEndpoints } from '@/shared/api/endpoints'
import { openPage } from '@/test/msw'
import { renderWithProviders } from '@/test/render'
import { expectText, pressButton, spyOnToast } from '@/test/steps'

import { restoreMessages } from '../../restore.constants'
import { RestoreVersionDialog } from '../RestoreVersionDialog'

const item = itemFixtureByKey(projectIds.mentor, 'AR-007')

describe('RestoreVersionDialog', () => {
  it('restores the version, closes with a toast, and reloads what follows', async () => {
    const toasts = spyOnToast('success')
    const onChanged = vi.fn()
    renderWithProviders(
      <RestoreVersionDialog
        revisionKey={`item:${item.id}@1`}
        open
        onOpenChange={() => undefined}
        onClosed={() => undefined}
        onChanged={onChanged}
      />,
    )

    await pressButton('Restore')

    expect(toasts).toHaveBeenCalledWith('Restored version 1')
    expect(onChanged).toHaveBeenCalledOnce()
  })

  it('renders nothing for a string that is no key of a version', () => {
    const { container } = renderWithProviders(
      <RestoreVersionDialog
        revisionKey="not-a-key"
        open
        onOpenChange={() => undefined}
        onClosed={() => undefined}
        onChanged={() => undefined}
      />,
    )

    expect(container).toBeEmptyDOMElement()
  })

  it('stays open with a toast when the restore fails', async () => {
    const toasts = spyOnToast('error')
    // The run works: the mock refuses the change.
    openPage('/?mock-run-status=running')
    const specificationItem = itemFixtureByKey(projectIds.mentor, 'REQ-001')
    renderWithProviders(
      <RestoreVersionDialog
        revisionKey={`item:${specificationItem.id}@1`}
        open
        onOpenChange={() => undefined}
        onClosed={() => undefined}
        onChanged={() => undefined}
      />,
    )

    await pressButton('Restore')

    expect(toasts).toHaveBeenCalledWith(recordChangeMessages.locked)
  })

  it('says that the content changed when the item moved on since it was read', async () => {
    const toasts = spyOnToast('error')
    // Another change made a new version after the page read the item.
    server.use(
      http.post(apiEndpoints.itemRestore.pattern, () => versionConflict('The item moved on.')),
    )
    renderWithProviders(
      <RestoreVersionDialog
        revisionKey={`item:${item.id}@1`}
        open
        onOpenChange={() => undefined}
        onClosed={() => undefined}
        onChanged={() => undefined}
      />,
    )

    await pressButton('Restore')

    expect(toasts).toHaveBeenCalledWith(restoreMessages.changedSince)
  })

  it('speaks of a document when the record is an artifact', async () => {
    const analysis = artifactFixtureByKind(projectIds.mentor, 'requirements_analysis')
    renderWithProviders(
      <RestoreVersionDialog
        revisionKey={`artifact:${analysis.id}@2`}
        open
        onOpenChange={() => undefined}
        onClosed={() => undefined}
        onChanged={() => undefined}
      />,
    )

    expect(await screen.findByRole('alertdialog')).toHaveTextContent(
      'Restore version 2 of this document?',
    )
    await expectText(/The document and each of its items/)
  })
})
