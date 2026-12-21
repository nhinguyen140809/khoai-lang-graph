import type { ContentSchema } from '@/modules/workflow/entities'

/** Schemas reduced to the keywords that the rule reads. */
const withOnePrefix = { 'x-key-prefix': 'REQ' } as unknown as ContentSchema
const withNoPrefix = {} as ContentSchema
const withTwoPrefixes = {
  'x-key-prefix': 'BIG for a big one, SMALL for a small one',
  'x-key-prefix-by': { field: 'size', prefixes: { big: 'BIG', small: 'SMALL' } },
} as unknown as ContentSchema

/** The schema of a kind, the content of a new item, and the prefix of its key. */
export const newKeyPrefixCases = [
  { name: 'a kind with one prefix', schema: withOnePrefix, content: {}, prefix: 'REQ' },
  { name: 'a kind with no prefix', schema: withNoPrefix, content: {}, prefix: null },
  {
    name: 'the first value of a kind with two prefixes',
    schema: withTwoPrefixes,
    content: { size: 'big' },
    prefix: 'BIG',
  },
  {
    name: 'the second value of a kind with two prefixes',
    schema: withTwoPrefixes,
    content: { size: 'small' },
    prefix: 'SMALL',
  },
  {
    name: 'a kind with two prefixes and a content that chooses none',
    schema: withTwoPrefixes,
    content: {},
    prefix: null,
  },
]
