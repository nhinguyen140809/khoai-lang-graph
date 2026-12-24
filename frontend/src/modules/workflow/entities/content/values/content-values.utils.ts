import { isSameValue } from '@/shared/lib/collections'
import { quoteRange, textOf, type TextRange } from '@/shared/lib/text'

import type { WorkflowDefinition } from '../../definition/workflow-definition.types'
import { findValueList } from '../../definition/workflow-definition.utils'
import type { ContentField, RatingFields } from '../fields/content-fields.types'
import type { ContentValues } from './content-values.types'
import { fieldText } from './item-title.utils'
import { widgetValueRules } from './widget-value-rules.utils'

// The values of the fields of a content, given the fields of its schema: how a value reads as
// text, which fields two contents differ in, and where a quote sits. The fields themselves are read from the schema in
// `content-fields.utils.ts`.

/** Whether the value of a field is a list: it starts empty, and is never stored as null. */
export function hasListValue(field: Pick<ContentField, 'widget'>): boolean {
  return widgetValueRules[field.widget].hasListValue
}

/** Whether the entries of a rating list are in groups, each under its own heading: its schema names a group field. */
export function hasGroupedRatings(field: Pick<ContentField, 'rating'>): boolean {
  return field.rating !== null && field.rating.group !== null
}

/** The entries of a rating list in groups by the text of their group field, in the order the groups first appear; the entries with no text there share a group with no heading. */
export function ratingGroups(
  rating: Pick<RatingFields, 'group'>,
  entries: readonly Record<string, unknown>[],
): { heading: string | null; entries: Record<string, unknown>[] }[] {
  const groups = new Map<
    string | null,
    { heading: string | null; entries: Record<string, unknown>[] }
  >()
  for (const entry of entries) {
    const heading = rating.group === null ? null : fieldText({ content: entry }, rating.group)
    const group = groups.get(heading)
    if (group === undefined) groups.set(heading, { heading, entries: [entry] })
    else group.entries.push(entry)
  }
  return [...groups.values()]
}

/**
 * The fields whose value differs between two contents, read only fields included, with both
 * values: what a version changed, shown as a diff.
 */
export function contentChanges(
  fields: readonly ContentField[],
  before: ContentValues,
  after: ContentValues,
): { field: ContentField; before: unknown; after: unknown }[] {
  return fields
    .filter((field) => !isSameValue(before[field.name] ?? null, after[field.name] ?? null))
    .map((field) => ({
      field,
      before: before[field.name] ?? null,
      after: after[field.name] ?? null,
    }))
}

/**
 * Where the words of a quote sit in a content: the first `text` or `textarea` field that holds
 * them, in the order of the fields given (the main field first); a `list` entry is not searched.
 * Null when no field holds them.
 */
export function findQuote(
  fields: readonly ContentField[],
  content: ContentValues,
  quote: string,
): { field: string; range: TextRange } | null {
  for (const field of fields) {
    if (field.widget !== 'text' && field.widget !== 'textarea') continue
    const range = quoteRange(textOf(content[field.name]), quote)
    if (range !== null) return { field: field.name, range }
  }
  return null
}

/**
 * The title that the definition gives a value of a value list, such as "Must" for `must`; the
 * value itself when the field names no list, the definition has not loaded or the list lacks it.
 */
export function valueTitle(
  field: Pick<ContentField, 'valueList'>,
  value: string,
  definition: Pick<WorkflowDefinition, 'value_lists'> | undefined,
): string {
  if (field.valueList === null || definition === undefined) return value
  return (
    findValueList(definition, field.valueList)?.values.find(({ key }) => key === value)?.title ??
    value
  )
}
