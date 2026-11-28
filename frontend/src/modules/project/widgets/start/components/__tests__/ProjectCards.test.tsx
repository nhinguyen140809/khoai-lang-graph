import { screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { server } from '@/mocks/msw-server.setup'
import { IdPrefix, mockId } from '@/mocks/shared/db'
import { apiEndpoints } from '@/shared/api/endpoints'
import { HttpMethod } from '@/shared/api/http'
import { assertPresent } from '@/shared/lib/guards'
import { browserStorage, storageKey } from '@/shared/lib/storage'
import { serverErrorOn } from '@/test/msw'
import { renderWithProviders } from '@/test/render'
import { expectRole } from '@/test/steps'

import { ProjectCards } from '../ProjectCards'

describe('ProjectCards', () => {
  it('lists the projects of the user as links that open them, with a link on to all of them', async () => {
    renderWithProviders(<ProjectCards />)

    const list = await screen.findByRole('list')
    const links = await within(list).findAllByRole('link')
    expect(links.length).toBeGreaterThan(0)
    for (const link of links) expect(link.getAttribute('href')).toMatch(/^\/projects\/[^/]+$/)
    await expectRole('link', 'All projects')
  })

  it('marks the news of a project whose status asks for nothing, and keeps the status otherwise', async () => {
    // Clinic appointment booking is done, Parking permit portal waits for the user; both have
    // activity after the one seen.
    const seenAt = Object.fromEntries(
      [5, 6].map((number) => [mockId(IdPrefix.Project, number), '2000-01-01T00:00:00Z']),
    )
    browserStorage.setItem(
      storageKey('project-seen'),
      JSON.stringify({ state: { seenAt }, version: 0 }),
    )
    renderWithProviders(<ProjectCards />)

    const card = async (name: string) =>
      within(
        assertPresent(
          (await screen.findByRole('link', { name })).closest('li'),
          `${name} has no card`,
        ),
      )
    const done = await card('Clinic appointment booking')
    expect(done.getByLabelText('New activity')).toBeInTheDocument()
    const waiting = await card('Parking permit portal')
    expect(waiting.queryByLabelText('New activity')).toBeNull()
    browserStorage.removeItem(storageKey('project-seen'))
  })

  it('keeps its heading above the error when the projects fail to load', async () => {
    server.use(serverErrorOn(HttpMethod.Get, apiEndpoints.projects.path()))
    renderWithProviders(<ProjectCards />)

    await screen.findByRole('alert')
    await expectRole('heading', 'Your projects')
  })
})
