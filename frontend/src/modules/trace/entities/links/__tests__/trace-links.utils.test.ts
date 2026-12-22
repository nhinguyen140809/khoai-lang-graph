import { describe, expect, it } from 'vitest'

import { isLinkOutOfDate, linkSentence } from '../trace-links.utils'
import { outOfDateCases } from './trace-links.utils.data'

describe('isLinkOutOfDate', () => {
  it.each(outOfDateCases)('answers for $name', ({ link, target, expected }) => {
    expect(isLinkOutOfDate(link, target)).toBe(expected)
  })
})

describe('linkSentence', () => {
  it('writes the sentence of the link', () => {
    expect(
      linkSentence(
        'Layered booking flow',
        { key: 'derived_from', title: 'Based on' },
        'Students book a session at once',
      ),
    ).toBe('Layered booking flow is based on Students book a session at once.')
  })

  it('reads the words of the interview through the same sentence', () => {
    expect(
      linkSentence(
        'Students book a session at once',
        { key: 'evidenced_by', title: 'Evidenced by' },
        'I want to book without writing to anyone',
      ),
    ).toBe(
      'Students book a session at once is evidenced by I want to book without writing to anyone.',
    )
  })

  it('reads the words of its type', () => {
    expect(
      linkSentence(
        'Fast has no number',
        { key: 'concerns', title: 'Applies to' },
        'Search mentors',
      ),
    ).toBe('Fast has no number applies to Search mentors.')
  })

  it('says that the item has a link of a type it holds no words for', () => {
    expect(
      linkSentence(
        'Fast has no number',
        { key: 'made_with', title: 'Made with' },
        'Search mentors',
      ),
    ).toBe('Fast has no number has a "Made with" link to Search mentors.')
  })
})
