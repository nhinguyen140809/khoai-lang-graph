import { readingMostMs, readingPerWordMs, readingSettleMs } from './reading.constants'

/**
 * How long a text takes to read through, at the pace of reading on a screen: room to come to it,
 * then the time of each of its words, and no longer than a while however many there are, for the
 * whole of the text stays somewhere else.
 */
export function readingMsOf(text: string): number {
  const words = text.match(/\S+/g)?.length ?? 0
  return Math.min(readingSettleMs + words * readingPerWordMs, readingMostMs)
}
