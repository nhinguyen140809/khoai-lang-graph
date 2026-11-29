import { ESLint } from 'eslint'
import tseslint from 'typescript-eslint'
import { describe, expect, it } from 'vitest'

import { frontendRoot } from '../../lib/paths.utils.js'
import { restrictSyntax } from '../../lib/syntax/restrict-syntax.utils.js'
import tailwind from '../tailwind.js'

// The two rules alone, without the types of the project, which a text that is no file has not.
const eslint = new ESLint({
  cwd: frontendRoot,
  overrideConfigFile: true,
  overrideConfig: [
    {
      files: ['**/*.tsx'],
      languageOptions: { parser: tseslint.parser },
      rules: restrictSyntax('joinedClasses'),
    },
    ...tailwind,
  ],
})

/** The rules that report a component with these classes. */
async function rulesReporting(className) {
  const [result] = await eslint.lintText(
    `export const Box = ({ isDrawn }: { isDrawn: boolean }) => <div className=${className} />`,
    { filePath: 'src/box.tsx' },
  )
  return result?.messages.map(({ ruleId }) => ruleId)
}

describe('the classes of a component', () => {
  it.each([
    { name: 'two names glued into one', className: '"px-2 py-2mr-2"' },
    { name: 'a name with a typo', className: '"rouded-lg"' },
  ])('reports $name as a class Tailwind does not know', async ({ className }) => {
    expect(await rulesReporting(className)).toEqual(['better-tailwindcss/no-unknown-classes'])
  })

  it.each([
    { name: 'a template literal', className: "{`py-2${isDrawn ? 'mr-2' : ''}`}" },
    { name: 'a plus', className: "{'py-2' + (isDrawn ? 'mr-2' : '')}" },
    { name: 'a template literal inside cn', className: '{cn(`py-2 ${String(isDrawn)}`)}' },
  ])('reports classes joined with $name', async ({ className }) => {
    expect(await rulesReporting(className)).toContain('no-restricted-syntax')
  })

  it('takes a plus of numbers, such as the one of an index, which joins no classes', async () => {
    expect(await rulesReporting("{['py-1', 'py-2'][(Number(isDrawn) + 1) % 2]}")).toEqual([])
  })

  it('takes known classes joined with cn, and the classes of the app and of its libraries', async () => {
    expect(await rulesReporting("{cn('surface-glass nodrag py-2', isDrawn && 'mr-2')}")).toEqual([])
  })
})
