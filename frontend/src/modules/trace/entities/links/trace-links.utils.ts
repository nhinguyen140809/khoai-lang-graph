import { type ArtifactItem, reviewStatus } from '@/modules/artifact/entities/@x/trace'

import { linkTypeWords } from './trace-links.constants'
import type { LinkSentenceParts, TraceLink } from './trace-links.types'

/**
 * Whether a link is out of date: it was made against an older version of its target, or its target
 * was replaced. The source then needs a new look.
 */
export function isLinkOutOfDate(
  link: Pick<TraceLink, 'target_version'>,
  target: Pick<ArtifactItem, 'version' | 'review_status'>,
): boolean {
  return link.target_version < target.version || target.review_status === reviewStatus.superseded
}

/** The words a link of a type the map does not hold reads between its two items. */
export function hasALinkTo(linkTitle: string): string {
  return `has a "${linkTitle}" link to`
}

/**
 * The pieces of one sentence of a link, so a screen can draw the names of both items as links
 * while the words between them stay text: the title of the source, the words between the two
 * titles, and the title of the target. `linkSentence` joins them; the list of the links reads
 * the parts to link each title to the page of its item.
 */
export function linkSentenceParts(
  source: string,
  linkType: { key: string; title: string },
  target: string,
): LinkSentenceParts {
  const verb = linkTypeWords[linkType.key] ?? hasALinkTo(linkType.title)
  return {
    before: '',
    source,
    between: ` ${verb} `,
    target,
    // A title that ends a sentence of its own keeps its own full stop.
    after: /[.!?]$/.test(target) ? '' : '.',
  }
}

/**
 * One sentence of a link, with the titles of both items: "Layered booking flow is based on
 * Students book a session at once." The words between the two titles come from the
 * map of the link types; a type the map does not hold says that the item has a link of that type.
 */
export function linkSentence(
  source: string,
  linkType: { key: string; title: string },
  target: string,
): string {
  const parts = linkSentenceParts(source, linkType, target)
  return `${parts.before}${parts.source}${parts.between}${parts.target}${parts.after}`
}
