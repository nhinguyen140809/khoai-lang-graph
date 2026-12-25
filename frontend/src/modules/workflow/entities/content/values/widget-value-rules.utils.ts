import type { FieldWidget } from '../fields/content-fields.types'

// What each widget implies for the value of its field. Content reads look the widget up here
// instead of branching on its name, so a widget that the schema can name has its row, and
// TypeScript reports a widget without one.

interface WidgetValueRule {
  /** The value is a list: it starts empty, and is never stored as null. */
  hasListValue: boolean
}

const plainValue: WidgetValueRule = { hasListValue: false }
const plainList: WidgetValueRule = { hasListValue: true }

export const widgetValueRules = {
  text: plainValue,
  textarea: plainValue,
  select: plainValue,
  number: plainValue,
  boolean: plainValue,
  list: plainList,
  tags: plainList,
  'object-list': plainList,
  separator: plainValue,
  'avatar-list': plainList,
  badge: plainValue,
  'rating-list': plainList,
} as const satisfies Record<FieldWidget, WidgetValueRule>
