import { describe, expect, it } from 'vitest'

import { assertPresent } from '@/shared/lib/guards'

import type { OutlineItem } from '../../items/items.types'
import { documentBlocks } from '../document-blocks.utils'
import { folderThumbnails } from '../folder-thumbnails.utils'
import type { OutlineNode } from '../outline.types'
import { artifactOutline } from '../outline.utils'
import {
  outlineBreadcrumb,
  outlineNeighbors,
  outlinePath,
  outlineSequence,
} from '../outline-path.utils'
import { issueKindFixtures, kindViewFixtures, mentorDocument } from './outline.utils.data'

// The backlog of the mentor project holds two epics, with two and four user stories under them.
const backlog = mentorDocument('product_backlog')
const keys = ['EP-001', 'US-001', 'US-002', 'EP-002', 'US-003', 'US-004', 'US-005', 'US-006']

function itemOf(key: string): OutlineItem {
  return assertPresent(
    backlog.items.find((item) => item.key === key),
    `No item ${key}`,
  )
}

function outlineWith(items: readonly OutlineItem[]): OutlineNode[] {
  return artifactOutline({
    artifact: backlog.artifact,
    artifactSchema: kindViewFixtures.get('product_backlog')?.schema,
    items,
    itemKinds: backlog.itemKinds,
    kinds: kindViewFixtures,
    issueKinds: issueKindFixtures,
  })
}

function keysOnPage(items: readonly OutlineItem[]): string[] {
  return documentBlocks(
    { items, itemKinds: backlog.itemKinds, kinds: kindViewFixtures },
    { artifactDisplay: 'document' },
  ).flatMap((block) => (block.type === 'items' ? block.items.map(({ key }) => key) : []))
}

describe('an item that holds items of its kind', () => {
  const nodes = outlineWith(backlog.items)

  it('holds them in the outline, and the group counts every item', () => {
    const [group] = nodes

    expect(group).toMatchObject({ type: 'group', count: keys.length })
    const epics = group?.type === 'group' ? group.children : []
    expect(
      epics.map((node) =>
        node.type === 'item' ? [node.item.key, node.under?.nodes.length] : node.type,
      ),
    ).toEqual([
      ['EP-001', 2],
      ['EP-002', 4],
    ])
    const statuses = group?.type === 'group' ? group.statusCounts : []
    expect(statuses.reduce((total, { count }) => total + count, 0)).toBe(keys.length)
  })

  it('is read before them, one after the other', () => {
    expect(outlineSequence(nodes).map(({ key }) => key)).toEqual(keys)
    expect(outlineNeighbors(nodes, itemOf('US-002').id)).toMatchObject({
      index: 3,
      previous: { key: 'US-001' },
      next: { key: 'EP-002' },
    })
  })

  it('stands with them on the page of the document, in the same order', () => {
    expect(keysOnPage(backlog.items)).toEqual(keys)
  })

  it('gives its folder a thumbnail for each of them', () => {
    const [group] = nodes
    const inside = group?.type === 'group' ? group.children : []

    expect(folderThumbnails(inside, kindViewFixtures)).toHaveLength(keys.length)
  })

  it('is the step above them in the path of the outline and of the item page', () => {
    const story = itemOf('US-003')
    const path = outlinePath(nodes, `item:${story.id}`)
    const steps = outlineBreadcrumb(story, { items: backlog.items, kinds: kindViewFixtures })

    expect(path.map(({ title }) => title).slice(1)).toEqual(['Book a session', 'Book a free hour'])
    expect(steps.map(({ title }) => title)).toEqual(['User story', 'Book a session'])
  })

  it('leaves out no item that sits under it, under another one or under nothing it knows', () => {
    const loose = backlog.items.map((item) => {
      if (item.key === 'US-001') return { ...item, parent_item_id: null }
      if (item.key === 'US-002') return { ...item, parent_item_id: 'gone' }
      return item
    })

    expect(keysOnPage(loose).toSorted()).toEqual(keys.toSorted())
    expect(
      outlineSequence(outlineWith(loose))
        .map(({ key }) => key)
        .toSorted(),
    ).toEqual(keys.toSorted())
  })

  it('leaves out no item whose parent is of another kind', () => {
    const story = itemOf('US-001')
    const requirement = assertPresent(
      mentorDocument('requirement_specification').items.find(
        ({ kind }) => kind === 'spec_requirement',
      ),
      'No requirement',
    )
    const items = [{ ...story, parent_item_id: requirement.id }, requirement]

    expect(keysOnPage(items).toSorted()).toEqual([requirement.key, 'US-001'].toSorted())
  })
})
