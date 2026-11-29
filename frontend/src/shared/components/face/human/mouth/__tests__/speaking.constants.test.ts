import { describe, expect, it } from 'vitest'

import { faceCatalog } from '../../human-face.constants'
import { humanSpeakingMouths } from '../speaking.constants'

describe('the speaking rounds of the mouths', () => {
  it('name, for each family, mouths of that family or the one the face has, more than one of them', () => {
    const membersOf = new Map(
      faceCatalog.mouthFamilies.map((family) => [
        family.key,
        new Set(family.members.map(({ variant }) => variant)),
      ]),
    )

    for (const [key, round] of Object.entries(humanSpeakingMouths)) {
      const members = membersOf.get(key)
      expect(membersOf.has(key), key).toBe(true)
      expect(new Set(round.map(({ mouth }) => mouth)).size, key).toBeGreaterThanOrEqual(2)
      for (const step of round) {
        expect(step.ms, `${key} ${step.mouth}`).toBeGreaterThan(0)
        expect(
          step.mouth === 'rest' || (members?.has(step.mouth) ?? false),
          `${key} ${step.mouth}`,
        ).toBe(true)
      }
    }
  })

  it('leaves the mouths that sit apart from the rest out of the rounds', () => {
    const named = new Set(
      Object.values(humanSpeakingMouths).flatMap((round) => round.map(({ mouth }) => mouth)),
    )

    expect(named.has('flat-line')).toBe(false)
    expect(named.has('tiny-line')).toBe(false)
  })

  it('keeps the mouth open at least six times as long as closed, for speech is mostly open', () => {
    const openMouths = new Set(['open-oh', 'droplet', 'squiggle', 'small-open'])

    for (const [key, round] of Object.entries(humanSpeakingMouths)) {
      const open = round
        .filter(({ mouth }) => openMouths.has(mouth))
        .reduce((sum, { ms }) => sum + ms, 0)
      const closed = round
        .filter(({ mouth }) => !openMouths.has(mouth))
        .reduce((sum, { ms }) => sum + ms, 0)

      expect(open, key).toBeGreaterThanOrEqual(closed * 6)
    }
  })

  it('moves a mouth that a round holds again: the place it sits at differs between steps that repeat it', () => {
    const placeAt = (step: { mouth: string; x?: number; y?: number }) =>
      `${String(step.x ?? 0)},${String(step.y ?? 0)}`

    for (const [key, round] of Object.entries(humanSpeakingMouths)) {
      for (let at = 0; at < round.length; at += 1) {
        const step = round[at]
        const next = round[(at + 1) % round.length]
        if (step !== undefined && next?.mouth === step.mouth) {
          expect(placeAt(step), `${key} ${step.mouth}`).not.toBe(placeAt(next))
        }
      }
    }
  })
})
