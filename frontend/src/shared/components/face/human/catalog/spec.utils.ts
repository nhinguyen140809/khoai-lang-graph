import { isRecord, isString } from '@/shared/lib/guards'
import { pickFrom } from '@/shared/lib/seed'

import { faceCatalog } from '../human-face.constants'
import type { FaceSpec, FaceTags } from '../human-face.types'
import { isFitting, palettesFitting, tokenTagsOf, variantsFitting } from './catalog.utils'

/** The numbers from 0 up to 1 that a text gives, one after another, drawn from the seed of the text (see the seed lib); named here so that the face keeps one entry point. */
export { randomOf } from '@/shared/lib/seed'

/**
 * The face spec that a value holds, when it is one: the choice of a person's face as the catalog
 * names it. Null for any other value: no face, or a shape that is not one.
 */
export function faceSpecOf(value: unknown): FaceSpec | null {
  if (!isRecord(value) || !isString(value.style)) return null
  const { style, palette } = value
  const { parts, colors } = value
  if (palette !== undefined && !isString(palette)) return null
  if (!isRecord(parts) || !isRecord(colors)) return null
  const partKeys: Record<string, string | null> = {}
  for (const [part, variant] of Object.entries(parts)) {
    if (variant !== null && !isString(variant)) return null
    partKeys[part] = variant
  }
  const colorKeys: Record<string, string> = {}
  for (const [role, token] of Object.entries(colors)) {
    if (!isString(token)) return null
    colorKeys[role] = token
  }
  return {
    style,
    ...(palette === undefined ? {} : { palette }),
    parts: partKeys,
    colors: colorKeys,
  }
}

/** The chance that a random face has a part it may go without (glasses, a beard, ...). */
const optionalChance = 0.3

/** The chance that a random face that may wear a lip color wears one. */
const lipstickChance = 0.6

/** Whether a face of the kind asked may wear a lip color: one that is not asked for a gender, or that is asked to be feminine. */
function isLipstickAsked(wanted: FaceTags): boolean {
  const genders = wanted.gender ?? []
  return genders.length === 0 || genders.includes('feminine')
}

/**
 * A face at random within what is asked: for every part, a variant that fits the tags (a part that
 * nothing fits is left to the seed; one that a face may go without is had about a third of the
 * time, and the face says so when it has none), a palette of colors that go together and fit the
 * tags (a white-haired face is of an age that has white hair), a lip color that shows on its skin
 * for some faces that may wear one (a lip color of the tags asked: a child has none but a natural
 * pink), and a pastel for the background.
 */
export function randomSpec(wanted: FaceTags, random: () => number): FaceSpec {
  const parts: Record<string, string | null> = {}
  for (const part of faceCatalog.parts) {
    const variant = pickFrom(variantsFitting(part.key, wanted), random)
    if (part.optional && (variant === undefined || random() > optionalChance))
      parts[part.key] = null
    else if (variant !== undefined) parts[part.key] = variant.key
  }
  const palette = pickFrom(palettesFitting(wanted), random)
  const lipChoices = (palette?.lips ?? []).filter((token) =>
    isFitting(tokenTagsOf('mouth', token), wanted),
  )
  const lips =
    isLipstickAsked(wanted) && random() < lipstickChance ? pickFrom(lipChoices, random) : undefined
  const background = pickFrom(
    faceCatalog.colors.find(({ role }) => role === 'background')?.tokens ?? [],
    random,
  )
  return {
    style: 'plain',
    ...(palette === undefined ? {} : { palette: palette.key }),
    parts,
    colors: {
      ...(background === undefined ? {} : { background: background.key }),
      ...(lips === undefined ? {} : { mouth: lips }),
    },
  }
}
