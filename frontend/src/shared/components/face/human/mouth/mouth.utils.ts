import type { MarkupNode } from '@/shared/lib/markup'
import { hashOf } from '@/shared/lib/seed'

import { partOf } from '../catalog/catalog.utils'
import { faceCatalog } from '../human-face.constants'
import type { FacePartFamily, FaceSpec, MouthRole, SpeakingStep } from '../human-face.types'
import { layerOf } from '../markup/markup.utils'

/** The family of mouths that a variant of the mouth is one of; none for a mouth that no family has. */
export function mouthFamilyOf(variant: string): FacePartFamily | undefined {
  return faceCatalog.mouthFamilies.find(({ members }) =>
    members.some((one) => one.variant === variant),
  )
}

/** The mouth a face has: the one its spec names, or one by its seed. */
export function mouthOf(seed: string, spec: FaceSpec | null | undefined): string {
  const variants = partOf('mouth')?.variants ?? []
  const named = spec?.parts.mouth
  if (named !== undefined && named !== null && variants.some(({ key }) => key === named)) {
    return named
  }
  return variants[hashOf(`${seed}:mouth`) % variants.length]?.key ?? ''
}

/** The mouth a step of speaking shows: the one the face itself has (`rest`) or the one it names. */
export function mouthOfStep(step: SpeakingStep, rest: string): string {
  return step.mouth === 'rest' ? rest : step.mouth
}

/**
 * The mouth a face with the mouth `rest` has when asked to look as `role`: its own while it rests,
 * or one of that kind from the family of its mouth, another than its own where the family has one
 * (`pick` says which, so that the same asks take the same). The smile keeps the face's own among
 * the choices, for a glad face resting on a smile of its family goes on showing it. A family with
 * none of the kind asked, or a mouth with no family, keeps its own.
 */
export function mouthShapeOf(rest: string, role: MouthRole, pick: number): string {
  if (role === 'rest') return rest
  const members = mouthFamilyOf(rest)?.members ?? []
  const choices = members.filter(
    (member) => member.kind === role && (member.variant !== rest || role === 'smile'),
  )
  const chosen = choices[pick % Math.max(choices.length, 1)]
  return chosen === undefined ? rest : chosen.variant
}

/** One drawing of a mouth, as a tree of elements from the art of the mouths, painted with the stand-in color of its role. */
export function mouthLayer(art: string): MarkupNode[] {
  return layerOf('mouth', art)
}
