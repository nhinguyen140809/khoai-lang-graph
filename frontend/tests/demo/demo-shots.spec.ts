import { expect } from '@playwright/test'

import { frontendUrl, userViewUrl } from '../shared/backend-env.constants'
import { test } from '../shared/fixtures.utils'
import { readDemoRun, shootDemo } from './demo-run.utils'

/** A bare spot of the trace canvas to drag from, and how far the chain is dragged to the left. */
const traceDrag = { x: 900, y: 660, by: 110 }

/**
 * Takes the results of the run that demo-run made. It only reads, so it can be run again at no
 * cost after a change of the screens.
 */
test('takes the results of the demonstration run', async ({ page, api, user }) => {
  const demo = await readDemoRun()
  if (demo === null) throw new Error('Run demo-run first: there is no run to show.')
  const artifacts = await api.listArtifacts(demo.projectId)
  const firstItem = async (kind: string) => {
    const artifact = artifacts.find((candidate) => candidate.kind === kind)
    expect(artifact, `an artifact of kind ${kind}`).toBeDefined()
    const items = await api.listItems(artifact?.id ?? '')
    return { artifact, item: items[0], lastItem: items.at(-1) }
  }

  const requirements = await firstItem('requirement_specification')
  await page.goto(`${userViewUrl}/projects/${demo.projectId}?work=chat&reader=documents`)
  await user.expectRole('heading', 'Documents')
  await shootDemo(page, 'result-documents')
  const reader = page.getByRole('complementary')
  await user.pressLink(requirements.artifact?.title ?? '', reader)
  await reader.getByRole('heading', { name: requirements.artifact?.title ?? '' }).waitFor()
  // The document shows its parts as folders; the folder of the requirements lists them.
  await user.pressLink(/^Requirement$/, reader)
  await shootDemo(page, 'result-requirements')
  await user.pressLink(String(requirements.item?.content.title), reader)
  await reader.getByRole('heading', { name: String(requirements.item?.content.title) }).waitFor()
  await shootDemo(page, 'result-requirement-open')

  const personas = await firstItem('persona_catalog')
  const persona = String(personas.item?.content.name)
  await page.goto(`${userViewUrl}/projects/${demo.projectId}?work=chat&reader=documents`)
  await user.pressLink(personas.artifact?.title ?? '', reader)
  await user.pressLink(/^Interviewee$/, reader)
  await user.pressLink(persona, reader)
  await reader.getByRole('heading', { name: persona }).waitFor()
  await shootDemo(page, 'result-persona')

  const developerProject = `${frontendUrl}/projects/${demo.projectId}`
  await page.goto(`${developerProject}/items/${requirements.item?.id ?? ''}`)
  await shootDemo(page, 'result-requirement-item')

  // The last requirement is the one traced: the first ones are what many others depend on, and their
  // chain does not fit on a screen.
  await page.goto(`${developerProject}/trace/items/${requirements.lastItem?.id ?? ''}`)
  await page.getByRole('heading', { name: /^Trace of / }).waitFor()
  // The canvas measures its nodes and fits them after it first draws.
  await page.waitForTimeout(8_000)
  // The list of documents gives its room to the chain, which is then centered in it.
  await page.getByRole('button', { name: 'Documents', exact: true }).click()
  await page.waitForTimeout(2_000)
  await page.getByRole('button', { name: /fit view/i }).click()
  await page.waitForTimeout(2_000)
  // What is wider than the screen is cut on the side of the evidence, not at the traced requirement.
  await page.mouse.move(traceDrag.x, traceDrag.y)
  await page.mouse.down()
  await page.mouse.move(traceDrag.x - traceDrag.by, traceDrag.y, { steps: 10 })
  await page.mouse.up()
  await page.waitForTimeout(1_000)
  await shootDemo(page, 'result-trace')
})
