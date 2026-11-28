import { Avatar, Style } from '@dicebear/core'

import { type MarkupNode, ownMarkupIds } from '@/shared/lib/markup'
import { hashOf } from '@/shared/lib/seed'

import { partOf, placeholderOf, tokensOf, variantOf } from '../catalog/catalog.utils'
import { eyebrowsOf } from '../eyebrows/eyebrow.utils'
import { eyesOf } from '../eyes/eye.utils'
import { faceArt, faceCatalog } from '../human-face.constants'
import type { FaceSpec } from '../human-face.types'
import { mouthOf } from '../mouth/mouth.utils'
import { faceTree, paintTokens } from './markup.utils'

/**
 * What the art is asked to draw: the variant of every part that the spec names, the eyes of the
 * face (see `eyesOf`) and the mouth of it (see `mouthOf`; both are drawn as a place that the page
 * fills, see `eyesSlotId` and `mouthSlotId`), and the seed for every other part. Each role is
 * painted with its own stand-in color, but the background, which the face does not move with (see
 * `backgroundOf`).
 */
export function optionsOf(
  seed: string,
  spec: FaceSpec | null | undefined,
): Record<string, unknown> {
  const named: Record<string, string | null> = { ...spec?.parts }
  named.eyes = eyesOf(seed, spec)
  named.mouth = mouthOf(seed, spec)
  named.eyebrows = eyebrowsOf(seed, spec)
  const options: Record<string, unknown> = { seed }
  for (const [part, key] of Object.entries(named)) {
    if (key === null) {
      if (partOf(part)?.optional === true) options[`${part}Probability`] = 0
      continue
    }
    const variant = variantOf(part, key)
    if (variant === undefined) continue
    options[`${part}Variant`] = variant.art
    if (partOf(part)?.optional === true) options[`${part}Probability`] = 100
  }
  for (const { role, fromSeed } of faceCatalog.colors) {
    if (fromSeed !== true) options[`${role}Color`] = [placeholderOf(role)]
  }
  return options
}

const style = new Style(faceArt)
const drawn = new Map<string, MarkupNode[]>()

/** The picture of a face as a tree of elements: drawn once for each seed, spec and drawing, as a mood changes back and forth between the same few. */
export function drawFace(seed: string, spec: FaceSpec | null | undefined): MarkupNode[] {
  const options = optionsOf(seed, spec)
  const tokens = tokensOf(spec, seed)
  const key = JSON.stringify([options, tokens])
  const known = drawn.get(key)
  if (known !== undefined) return known
  const tree = ownMarkupIds(
    paintTokens(faceTree(new Avatar(style, options).toString()), tokens),
    hashOf(key).toString(36),
  )
  drawn.set(key, tree)
  return tree
}
