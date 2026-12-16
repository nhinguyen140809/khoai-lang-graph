import { screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { artifactFixtureByKind } from '@/mocks/artifacts/fixtures/artifacts.fixtures'
import { projectIds } from '@/mocks/shared/db'
import { assertPresent } from '@/shared/lib/guards'
import { renderWithProviders } from '@/test/render'

import { useArtifactDocument } from '../../outline/hooks/useArtifactDocument'
import { ArtifactDocument } from '../ArtifactDocument'

function LoadedDocument({ artifactId }: { artifactId: string }) {
  const document = useArtifactDocument(artifactId)
  return document.state === 'success' ? (
    <ArtifactDocument
      data={document}
      renderItemLink={(item, title) => <a href={`/items/${item.key}`}>{title}</a>}
      isUnderReview={false}
      renderItemIdLink={(itemId, children) => <a href={`/participants/${itemId}`}>{children}</a>}
    />
  ) : null
}

describe('the table of the items of a document', () => {
  it('reads the title first, then the fields, and the key last', async () => {
    renderWithProviders(
      <LoadedDocument
        artifactId={artifactFixtureByKind(projectIds.mentor, 'requirements_analysis').id}
      />,
    )

    const [table] = await screen.findAllByRole('table')
    const headers = within(assertPresent(table, 'The document has no table')).getAllByRole(
      'columnheader',
    )

    expect(headers.map((header) => header.textContent)).toEqual(['Title', 'Topic', 'Key'])
  })
})

describe('the table of a backlog', () => {
  it('sets each story under its epic and says so', async () => {
    renderWithProviders(
      <LoadedDocument
        artifactId={artifactFixtureByKind(projectIds.mentor, 'product_backlog').id}
      />,
    )

    const [table] = await screen.findAllByRole('table')
    const rows = within(assertPresent(table, 'The document has no table')).getAllByRole('row')

    // The head, then the two epics, each followed by its stories.
    expect(rows).toHaveLength(9)
    expect(rows[1]).toHaveTextContent('Find a mentor')
    expect(rows[1]).not.toHaveTextContent('Under')
    expect(rows[2]).toHaveTextContent('Under Find a mentor:Search mentors by field')
    expect(rows[5]).toHaveTextContent('Under Book a session:Book a free hour')
  })
})
