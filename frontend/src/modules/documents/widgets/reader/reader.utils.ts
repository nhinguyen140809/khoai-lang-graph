import type { ThumbnailTarget } from '@/modules/artifact/entities'
import type { DocumentEntry } from '@/modules/documents/entities'
import { queryStringOf } from '@/shared/lib/url'
import { RouteParam } from '@/shared/routes'

import type { ReaderView } from './reader.types'

/** The value of `RouteParam.Reader` that opens the reader on the list of the documents. */
const DOCUMENTS = 'documents'

/** The value of `RouteParam.Folder` that opens the page of the document itself. */
const OVERVIEW = 'overview'

/**
 * What the query of the page names for the reader: a folder or the overview of a document, a
 * document, else an item, else the folder of the documents of one kind, else the list of the
 * documents; null for nothing.
 */
export function readerViewOf({
  documentId,
  folderId,
  groupKind,
  itemId,
  reader,
}: {
  documentId: string | null
  folderId: string | null
  groupKind: string | null
  itemId: string | null
  reader: string | null
}): ReaderView | null {
  if (documentId !== null && folderId === OVERVIEW) {
    return { kind: 'overview', artifactId: documentId }
  }
  if (documentId !== null && folderId !== null) {
    return { kind: 'folder', artifactId: documentId, nodeId: folderId }
  }
  if (documentId !== null) return { kind: 'document', artifactId: documentId }
  if (itemId !== null) return { kind: 'item', itemId }
  if (groupKind !== null) return { kind: 'group', documentKind: groupKind }
  if (reader === DOCUMENTS) return { kind: 'documents' }
  return null
}

/** A key that tells views apart, so that the reader starts afresh on another one. */
export function viewKey(view: ReaderView): string {
  switch (view.kind) {
    case 'documents':
      return 'documents'
    case 'group':
      return `group:${view.documentKind}`
    case 'document':
      return `document:${view.artifactId}`
    case 'overview':
      return `overview:${view.artifactId}`
    case 'folder':
      return `folder:${view.artifactId}:${view.nodeId}`
    case 'item':
      return `item:${view.itemId}`
  }
}

/** Whether two views show the same thing; false when one is missing. */
export function isSameView(first: ReaderView | null, second: ReaderView | null): boolean {
  return first !== null && second !== null && viewKey(first) === viewKey(second)
}

/** The parameters that name the view of the reader, which the reader alone owns; the rest of the query of the page belongs to the page. */
const readerParams = [
  RouteParam.Reader,
  RouteParam.Group,
  RouteParam.Document,
  RouteParam.Folder,
  RouteParam.Item,
] as const

/** The parameters that name one view of the reader. */
function paramsOf(view: ReaderView): Record<string, string> {
  switch (view.kind) {
    case 'documents':
      return { [RouteParam.Reader]: DOCUMENTS }
    case 'group':
      return { [RouteParam.Group]: view.documentKind }
    case 'document':
      return { [RouteParam.Document]: view.artifactId }
    case 'overview':
      return {
        [RouteParam.Document]: view.artifactId,
        [RouteParam.Folder]: OVERVIEW,
      }
    case 'folder':
      return {
        [RouteParam.Document]: view.artifactId,
        [RouteParam.Folder]: view.nodeId,
      }
    case 'item':
      return { [RouteParam.Item]: view.itemId }
  }
}

/**
 * The address of a page with the reader open on a view: the reader takes its own parameters,
 * named by the view, and keeps the rest of the query of the page, such as the mode of the work
 * area and the entry the chat scrolls to. A component that calls it needs a Suspense boundary
 * above it, since the query is read in the browser.
 */
export function readerAddress(path: string, view: ReaderView, query: URLSearchParams): string {
  const next = new URLSearchParams(query)
  for (const key of readerParams) next.delete(key)
  for (const [key, value] of Object.entries(paramsOf(view))) next.set(key, value)
  return `${path}${queryStringOf(next)}`
}

/**
 * The address of a page with the reader closed: every parameter of the reader goes, and the
 * rest of the query of the page stays as it is.
 */
export function readerClosedAddress(path: string, query: URLSearchParams): string {
  const next = new URLSearchParams(query)
  for (const key of readerParams) next.delete(key)
  return `${path}${queryStringOf(next)}`
}

/** The view that the thumbnail of a folder opens, in the document with this id. */
export function viewOfThumbnail(target: ThumbnailTarget, artifactId: string): ReaderView {
  switch (target.type) {
    case 'overview':
      return { kind: 'overview', artifactId }
    case 'folder':
      return { kind: 'folder', artifactId, nodeId: target.nodeId }
    case 'item':
      return { kind: 'item', itemId: target.item.id }
  }
}

/** What the thumbnail of an entry of the list opens: a document opens itself, and a group opens the folder of its kind; nothing for a document that is not started. */
export function viewOfEntry(entry: DocumentEntry): ReaderView | null {
  if (entry.type === 'group') return { kind: 'group', documentKind: entry.kind }
  return entry.artifact === null ? null : { kind: 'document', artifactId: entry.artifact.id }
}
