import { describe, expect, it } from 'vitest'

import type { Artifact, ArtifactItem, OutlineItem, Revision } from '@/modules/artifact/entities'
import { apiEndpoints } from '@/shared/api/endpoints'
import { HttpHeader, HttpStatus } from '@/shared/api/http'
import { callApi, getApiItems, openPage } from '@/test/msw'
import { itRejectsRequests } from '@/test/suites'

import { changeItem, recordArtifactChange } from '../../artifacts.changes'
import { findArtifact, findItem, findItemWithDeleted } from '../../artifacts.lookup'
import { analyzedPath, itemVersionRejectedCases } from './item-versions.handlers.data'
import { analysis, analysisItems, analyzedRequirement } from './items.handlers.data'

/** The keys of the items of the analysis, in outline order. */
async function outlineKeys() {
  return (await getApiItems<OutlineItem>(`${analysisItems}?limit=200`)).map(({ key }) => key)
}

async function readItem(path: string) {
  const answer = await callApi({ method: 'GET', path })
  return { status: answer.status, item: answer.body as ArtifactItem }
}

async function readAnalysis() {
  return (
    await callApi({ method: 'GET', path: apiEndpoints.artifact.path({ artifactId: analysis.id }) })
  ).body as Artifact
}

// The header that names the version of a record the mock server holds now, as a reader has it.
function readVersionOf(record: { version: number } | undefined) {
  if (record === undefined) throw new Error('The record is missing')
  return { [HttpHeader.IfMatch]: String(record.version) }
}

function deleteItem() {
  return callApi({
    method: 'DELETE',
    path: analyzedPath,
    headers: readVersionOf(findItem(analyzedRequirement.id)),
  })
}

function restoreItemVersion(version: number) {
  return callApi({
    method: 'POST',
    path: `${analyzedPath}/restore`,
    body: { version },
    headers: readVersionOf(findItemWithDeleted(analyzedRequirement.id)),
  })
}

function restoreAnalysisVersion(version: number) {
  return callApi({
    method: 'POST',
    path: apiEndpoints.artifactRestore.path({ artifactId: analysis.id }),
    body: { version },
    headers: readVersionOf(findArtifact(analysis.id)),
  })
}

/** Gives the analyzed requirement a new title, as a rework by an agent writes it. */
function reworkTitle(title: string) {
  const item = findItem(analyzedRequirement.id)
  if (item === undefined) throw new Error('The analyzed requirement is missing')
  changeItem(item, { content: { ...item.content, title } }, 'rework')
  recordArtifactChange(item.artifact_id, 'rework')
}

describe('the item version handlers', () => {
  itRejectsRequests(itemVersionRejectedCases)

  it('make an old version current again as a new version', async () => {
    reworkTitle('List mentors fast')

    const restored = await restoreItemVersion(analyzedRequirement.version)

    expect(restored.body).toMatchObject({
      version: analyzedRequirement.version + 2,
      content: { title: analyzedRequirement.content.title },
    })
    const revisions = await getApiItems<Revision>(`${analyzedPath}/revisions`)
    expect(revisions[0]).toMatchObject({ change_reason: 'restored' })
  })

  it('restore a version once the run has ended', async () => {
    openPage('/?mock-run-status=done')
    reworkTitle('List mentors fast')

    const restored = await restoreItemVersion(analyzedRequirement.version)

    expect(restored.status).toBe(HttpStatus.Ok)
  })

  it('leave a deleted item out of the lists, and keep its versions readable', async () => {
    const before = await readAnalysis()

    expect((await deleteItem()).status).toBe(HttpStatus.NoContent)

    expect((await readItem(analyzedPath)).status).toBe(HttpStatus.NotFound)
    expect(await outlineKeys()).not.toContain(analyzedRequirement.key)
    expect(
      (await readItem(`${analyzedPath}?version=${String(analyzedRequirement.version)}`)).item.key,
    ).toBe(analyzedRequirement.key)
    const revisions = await getApiItems<Revision>(`${analyzedPath}/revisions`)
    expect(revisions[0]).toMatchObject({ change_reason: 'deleted' })
    expect((await readAnalysis()).version).toBe(before.version + 1)
  })

  it('bring a deleted item back when a version is restored', async () => {
    await deleteItem()

    const restored = await restoreItemVersion(analyzedRequirement.version)

    expect(restored.status).toBe(HttpStatus.Ok)
    expect(await outlineKeys()).toContain(analyzedRequirement.key)
  })

  it('bring the items back to what they held when a version of the artifact is restored', async () => {
    const original = await readAnalysis()
    reworkTitle('List mentors fast')
    const afterFirstRework = await readAnalysis()
    reworkTitle('List mentors faster')

    await restoreAnalysisVersion(afterFirstRework.version)
    expect((await readItem(analyzedPath)).item.content.title).toBe('List mentors fast')

    await restoreAnalysisVersion(original.version)
    expect((await readItem(analyzedPath)).item.content.title).toBe(
      analyzedRequirement.content.title,
    )
  })
})
