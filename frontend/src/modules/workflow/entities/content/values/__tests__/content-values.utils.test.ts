import { describe, expect, it } from 'vitest'

import { contentSchemaFixtureByKind } from '@/mocks/workflow/artifact-kinds.fixtures'

import { contentFields, mainField } from '../../fields/content-fields.utils'
import { contentChanges, findQuote, hasListValue, valueTitle } from '../content-values.utils'
import { contentChangesCases, findQuoteCases, valueTitleCases } from './content-values.utils.data'

describe('hasListValue', () => {
  it.each([
    ['list', true],
    ['tags', true],
    ['object-list', true],
    ['avatar-list', true],
    ['text', false],
    ['textarea', false],
    ['select', false],
    ['number', false],
    ['boolean', false],
    ['separator', false],
    ['badge', false],
  ] as const)('says if %s has a list value: %s', (widget, hasList) => {
    expect(hasListValue({ widget })).toBe(hasList)
  })
})

describe('valueTitle', () => {
  const definition = {
    value_lists: [
      {
        key: 'priority',
        title: 'Priority',
        values: [{ key: 'must', title: 'Must', description: '' }],
      },
    ],
  }

  it.each(valueTitleCases)('gives $title for $name', ({ list, value, title }) => {
    expect(valueTitle({ valueList: list }, value, definition)).toBe(title)
  })

  it('gives the value while the definition loads', () => {
    expect(valueTitle({ valueList: 'priority' }, 'must', undefined)).toBe('must')
  })
})

describe('contentChanges', () => {
  it.each(contentChangesCases)('finds $name', ({ kind, before, after, changes }) => {
    const found = contentChanges(contentFields(contentSchemaFixtureByKind(kind)), before, after)

    expect(found.map(({ field, before: was, after: is }) => [field.name, was, is])).toEqual(changes)
  })

  it('names the read only fields too', () => {
    const fields = contentFields(contentSchemaFixtureByKind('persona'))

    const found = contentChanges(
      fields,
      { interview_status: 'completed', name: 'Ann' },
      {
        interview_status: 'completed',
        name: 'Bea',
      },
    )

    expect(found.map(({ field }) => field.name)).toEqual(['name'])
  })
})

describe('findQuote', () => {
  it.each(findQuoteCases)('finds the words $name', ({ quote, content, expected }) => {
    const schema = contentSchemaFixtureByKind('spec_requirement')
    // The fields in the order the caller searches them: the main field first, then the rest.
    const main = mainField(schema)
    const ordered =
      main === undefined
        ? contentFields(schema)
        : [main, ...contentFields(schema).filter((field) => field !== main)]

    const found = findQuote(ordered, content, quote)

    expect(found === null ? null : { field: found.field, start: found.range.start }).toEqual(
      expected,
    )
  })

  it('does not search the entries of a list', () => {
    const fields = contentFields({
      title: 'Kind',
      properties: {
        criteria: { type: 'array', 'x-ui-widget': 'list', items: { type: 'string' } },
        statement: { type: 'string', 'x-ui-widget': 'textarea' },
      },
    })

    expect(
      findQuote(fields, { criteria: ['shall list mentors'], statement: 'x' }, 'shall list mentors'),
    ).toBeNull()
  })
})
