// The 32-bit FNV-1a hash: the offset basis and the prime of the algorithm.
const fnvOffset = 2166136261
const fnvPrime = 16777619

/** A whole number from a text, the same for the same text: the seed of everything a name looks like. */
export function hashOf(text: string): number {
  let hash = fnvOffset
  for (const letter of text) {
    hash = Math.imul(hash ^ (letter.codePointAt(0) ?? 0), fnvPrime)
  }
  return hash >>> 0
}

/**
 * A seed with its bits stirred (the finalizer of the 32-bit murmur3 hash), so that texts that
 * hash to numbers with a pattern between them, such as one that is about twice another, do not
 * give looks that are alike.
 */
export function stirred(seed: number): number {
  let mixed = seed ^ (seed >>> 16)
  mixed = Math.imul(mixed, 0x85ebca6b)
  mixed ^= mixed >>> 13
  mixed = Math.imul(mixed, 0xc2b2ae35)
  return (mixed ^ (mixed >>> 16)) >>> 0
}

/** The numbers from 0 up to 1 that a seed gives, one after another (the mulberry32 generator). */
export function streamOf(seed: number): () => number {
  let state = seed
  return () => {
    state = (state + 0x6d2b79f5) >>> 0
    let mixed = Math.imul(state ^ (state >>> 15), state | 1)
    mixed ^= mixed + Math.imul(mixed ^ (mixed >>> 7), mixed | 61)
    return ((mixed ^ (mixed >>> 14)) >>> 0) / 4294967296
  }
}

/** The numbers from 0 up to 1 that a text gives, one after another, so that the same text gives the same draws: the stream of its seed, which never fails (a text that hashes to nothing draws from 1). */
export function randomOf(text: string): () => number {
  return streamOf(hashOf(text) || 1)
}

/** One item of a list, taken by where the numbers fall; none when the list is empty. */
export function pickFrom<Item>(list: readonly Item[], next: () => number): Item | undefined {
  return list[Math.floor(next() * list.length)]
}
