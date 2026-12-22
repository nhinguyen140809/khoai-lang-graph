/** The link type that builds one item from another. */
export const derivedFrom = 'derived_from'

/** The link type that ties an item to the words of an interview message it was taken from. */
export const evidencedBy = 'evidenced_by'

/**
 * How the type of a link reads between its two items in a sentence, by its key: the item the
 * link leaves comes first, the item it reaches last.
 * A type the map does not hold reads by its title, in the words of `hasALinkTo`.
 */
export const linkTypeWords = {
  derived_from: 'is based on',
  evidenced_by: 'is evidenced by',
  stated_by: 'is stated by',
  involves: 'involves',
  concerns: 'applies to',
  resolved_by: 'is resolved by',
  flags: 'points out',
  depends_on: 'depends on',
  duplicates: 'is the same as',
  supersedes: 'replaces',
} as Record<string, string>
