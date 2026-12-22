import { describe, it } from 'vitest'

import type { ItemLinksResult } from '@/modules/trace/entities'
import { renderWithProviders } from '@/test/render'
import { expectNoRole, pressButton } from '@/test/steps'

import { ItemLinkLineBlock } from '../ItemLinks'

const links = {
  state: 'success',
  outgoing: [
    {
      linkType: 'derived_from',
      title: 'Based on',
      rows: [
        {
          link: {
            id: 'l1',
            source_item_id: 'item',
            target_item_id: 'other-1',
            link_type: 'derived_from',
            target_version: 1,
            target_quote: null,
            source_quote: null,
            note: null,
          },
          other: {
            id: 'other-1',
            artifact_id: 'artifact-1',
            key: 'AR-001',
            kind: 'analyzed_requirement',
            version: 1,
            review_status: 'approved' as const,
            content: { title: 'Requirement 1', statement: 'x' },
          },
          kindTitle: 'Analysed requirement',
          title: 'Requirement 1',
          isOutOfDate: false,
        },
      ],
    },
  ],
  incoming: [],
  count: 1,
  fieldMarks: new Map(),
  rowsByLinkId: new Map(),
} satisfies ItemLinksResult

describe('ItemLinkLineBlock', () => {
  it('shows a link of the item with no action on it', async () => {
    renderWithProviders(<ItemLinkLineBlock projectId="p1" links={links} />)

    await pressButton('Analysed requirement, Requirement 1')

    expectNoRole('button', 'More actions')
  })
})
