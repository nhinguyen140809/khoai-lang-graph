import { describe, expect, it } from 'vitest'

import type { Artifact } from '@/modules/artifact/entities'
import type { DocumentEntry } from '@/modules/documents/entities'

import {
  isSameView,
  readerAddress,
  readerClosedAddress,
  readerViewOf,
  viewOfEntry,
  viewOfThumbnail,
} from '../reader.utils'
import { addressCases, sameViewCases, viewCases } from './reader.utils.data'

describe('readerViewOf', () => {
  it.each(viewCases)('reads $name', ({ params, view }) => {
    expect(readerViewOf(params)).toEqual(view)
  })
})

describe('isSameView', () => {
  it.each(sameViewCases)('is $isSame for $name', ({ first, second, isSame }) => {
    expect(isSameView(first, second)).toBe(isSame)
  })
})

describe('readerAddress', () => {
  it.each(addressCases)('opens the reader on $name', ({ view, address }) => {
    expect(readerAddress('/projects/p1', view, new URLSearchParams())).toBe(address)
  })

  it('keeps the query of the page that the reader does not own', () => {
    const query = new URLSearchParams('work=playground&entry=e9')
    const address = readerAddress('/projects/p1', { kind: 'documents' }, query)
    expect(address).toBe('/projects/p1?work=playground&entry=e9&reader=documents')
  })

  it('takes the parameters of the reader it shows before, for the view it opens now', () => {
    const query = new URLSearchParams('work=playground&reader=documents&folder=overview')
    const address = readerAddress('/projects/p1', { kind: 'document', artifactId: 'a1' }, query)
    expect(address).toBe('/projects/p1?work=playground&document=a1')
  })
})

describe('readerClosedAddress', () => {
  it('takes every parameter of the reader and keeps the rest of the query', () => {
    const query = new URLSearchParams('work=playground&reader=documents&entry=e9')
    expect(readerClosedAddress('/projects/p1', query)).toBe('/projects/p1?work=playground&entry=e9')
  })
})

describe('viewOfThumbnail', () => {
  it('opens the overview, a folder or an item of the document', () => {
    expect(viewOfThumbnail({ type: 'overview' }, 'a1')).toEqual({
      kind: 'overview',
      artifactId: 'a1',
    })
    expect(viewOfThumbnail({ type: 'folder', nodeId: 'section:s1' }, 'a1')).toEqual({
      kind: 'folder',
      artifactId: 'a1',
      nodeId: 'section:s1',
    })
    expect(
      viewOfThumbnail(
        {
          type: 'item',
          item: { id: 'i1' } as Extract<
            Parameters<typeof viewOfThumbnail>[0],
            { type: 'item' }
          >['item'],
        },
        'a1',
      ),
    ).toEqual({ kind: 'item', itemId: 'i1' })
  })
})

describe('viewOfEntry', () => {
  const artifact = { id: 'a1' } as Artifact

  it('opens a document by its artifact, and a document that is not started by nothing', () => {
    const entry = { type: 'document', kind: 'k', title: 'K', mark: 'draft' } as const

    expect(viewOfEntry({ ...entry, artifact })).toEqual({ kind: 'document', artifactId: 'a1' })
    expect(viewOfEntry({ ...entry, artifact: null })).toBeNull()
  })

  it('opens a group by the folder of its kind, even when it holds one document', () => {
    const group: DocumentEntry = {
      type: 'group',
      kind: 'interview_transcript',
      title: 'Interview transcripts',
      subjectItemKind: null,
      documents: [{ artifact, mark: 'draft' }],
      notStarted: [],
      mark: 'draft',
    }

    expect(viewOfEntry(group)).toEqual({ kind: 'group', documentKind: 'interview_transcript' })
  })
})
