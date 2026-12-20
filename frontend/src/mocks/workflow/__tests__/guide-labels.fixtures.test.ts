import { globSync, readFileSync } from 'node:fs'
import { resolve } from 'node:path'

import { describe, expect, it } from 'vitest'

const docs = resolve(process.cwd(), '../docs')
const read = (path: string) => readFileSync(path, 'utf8')

/** The words that the app can show: its own, and those of the workflow definition. */
const words = [
  ...globSync('src/{app,modules,shared}/**/*.{ts,tsx}', {
    exclude: (path) => path.includes('__tests__'),
  }),
  resolve(docs, 'workflow/requirements_engineering.v2.json'),
]
  .map(read)
  .join('\n')

/** The names of buttons and places, which a page of the guide writes in bold. */
const labelsOf = (page: string) => [...page.matchAll(/\*\*(.+?)\*\*/g)].map(([, label]) => label)

describe('the guide', () => {
  it.each(globSync(resolve(docs, 'guide/*.md')))('names only labels that exist: %s', (path) => {
    const missing = labelsOf(read(path)).filter((label = '') => !words.includes(label))

    expect(missing).toEqual([])
  })
})
