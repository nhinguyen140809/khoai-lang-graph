import { hashOf } from '@/shared/lib/seed'

import { faceCatalog, monochromePalette } from '../human-face.constants'
import type { FacePalette, FacePart, FaceSpec, FaceTags, FaceVariant } from '../human-face.types'

/** The part of the catalog with this key, if it has one. */
export function partOf(key: string): FacePart | undefined {
  return faceCatalog.parts.find((part) => part.key === key)
}

/** The variant of a part with this key, if it has one. */
export function variantOf(part: string, key: string): FaceVariant | undefined {
  return partOf(part)?.variants.find((variant) => variant.key === key)
}

/** The variants of a part that fit what is asked: for each category of tags that the request names, a variant that has one of the values asked. */
export function variantsFitting(part: string, wanted: FaceTags): FaceVariant[] {
  return (partOf(part)?.variants ?? []).filter((variant) => isFitting(variant.tags, wanted))
}

/** Whether tags fit what is asked: for each kind of tag that the request names, one of the values asked is one of theirs. */
export function isFitting(tags: FaceTags, wanted: FaceTags): boolean {
  return Object.entries(wanted).every(
    ([category, values]) =>
      values.length === 0 || values.some((value) => tags[category]?.includes(value)),
  )
}

/** The tags of a token of a role: none for a token that fits every tag. */
export function tokenTagsOf(role: string, token: string): FaceTags {
  return (
    faceCatalog.colors.find((color) => color.role === role)?.tokens.find(({ key }) => key === token)
      ?.tags ?? {}
  )
}

/** The palettes of colors that go together, other than the one of black on white, that fit what is asked. */
export function palettesFitting(wanted: FaceTags): FacePalette[] {
  return faceCatalog.palettes.filter(
    ({ key, tags }) => key !== monochromePalette && isFitting(tags, wanted),
  )
}

/** The palette that a face is drawn in: the one that the spec names, or else one of the natural palettes by the seed (the black on white one and the dyed ones are only had by name). */
export function paletteOf(
  spec: FaceSpec | null | undefined,
  seed: string,
): FacePalette | undefined {
  const named = faceCatalog.palettes.find(({ key }) => key === spec?.palette)
  if (named !== undefined) return named
  const natural = faceCatalog.palettes.filter(({ fromSeed }) => fromSeed === true)
  return natural[hashOf(`${seed}:palette`) % natural.length]
}

/** The color that stands in the art for the role, until the token of the face replaces it: one of its own for every role, so that the roles stay apart. */
export function placeholderOf(role: string): string {
  const index = faceCatalog.colors.findIndex((color) => color.role === role)
  return `#7a7a${(index + 16).toString(16)}`
}

/** What paints with the token of a role: the custom property that the style sheet of the face holds its value in. */
export function tokenVar(role: string, token: string): string {
  return `var(--human-face-${role}-${token})`
}

/** The token that each role is drawn in: the one that the spec names, else one by the seed for a role that takes its token so (the background), else the one of the palette of the face. */
export function tokensOf(spec: FaceSpec | null | undefined, seed: string): Record<string, string> {
  const palette = paletteOf(spec, seed)
  return Object.fromEntries(
    faceCatalog.colors.map(({ role, tokens, fromSeed }) => {
      const named = spec?.colors[role]
      const isNamed = named !== undefined && tokens.some(({ key }) => key === named)
      const fallback =
        fromSeed === true
          ? tokens[hashOf(`${seed}:${role}`) % tokens.length]?.key
          : (palette?.tokens[role] ?? tokens[0]?.key)
      return [role, isNamed ? named : (fallback ?? '')]
    }),
  )
}

/** What paints the background of a face: the pastel that the spec names, or that the seed takes. It is the frame of the face, so that it stays where it is while the face moves in it. */
export function backgroundOf(seed: string, spec: FaceSpec | null | undefined): string {
  return tokenVar('background', tokensOf(spec, seed).background ?? '')
}
