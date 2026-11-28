import { element, type MarkupNode } from '@/shared/lib/markup'
import { hashOf } from '@/shared/lib/seed'

import { partOf, placeholderOf, variantOf } from '../catalog/catalog.utils'
import { faceCatalog } from '../human-face.constants'
import type {
  EyeLayerOptions,
  EyeRole,
  EyeShape,
  FacePartFamily,
  FaceSpec,
  IrisSpot,
} from '../human-face.types'
import { eyesMiddleY } from './eye.constants'
import { humanEyeArt } from './eye-art.constants'

/** The eyes of a face: the one that the spec names, else one that a seed picks from the eyes that are open (a face at rest has its eyes open; a spec may still name shut ones). */
export function eyesOf(seed: string, spec: FaceSpec | null | undefined): string {
  const variants = partOf('eyes')?.variants ?? []
  const named = spec?.parts.eyes
  if (named !== undefined && named !== null && variants.some(({ key }) => key === named)) {
    return named
  }
  const shut = new Set(
    faceCatalog.eyeFamilies.flatMap(({ members }) =>
      members
        .filter(({ kind }) => kind === 'shut' || kind === 'smile')
        .map(({ variant }) => variant),
    ),
  )
  const open = variants.filter(({ key }) => !shut.has(key))
  const picks = open.length > 0 ? open : variants
  return picks[hashOf(`${seed}:eyes`) % picks.length]?.key ?? ''
}

/** The family of eyes that a variant of the eyes is one of; none for an eye that no family has. */
export function familyOf(variant: string): FacePartFamily | undefined {
  return faceCatalog.eyeFamilies.find(({ members }) =>
    members.some((one) => one.variant === variant),
  )
}

/**
 * The eyes that a face with the eyes `rest` has when asked to look as `role`: its own (`rest`), or
 * one of the kind asked from its family, another than its own where there are some (`pick` says
 * which, so that two eyes asked the same take the same). A family with none of the kind asked
 * gives an open eye, and a face with no family, or no other, keeps its own.
 */
export function eyeShapeOf(rest: string, role: EyeRole, pick: number): EyeShape {
  const own: EyeShape = { variant: rest, isFlipped: false, look: null }
  const members = familyOf(rest)?.members ?? []
  if (role === 'rest') return own
  const of = (kind: string) =>
    members.filter(
      (member) => member.kind === kind && (member.variant !== rest || kind === 'smile'),
    )
  const choices = of(role).length > 0 ? of(role) : of('open')
  const chosen = choices[pick % Math.max(choices.length, 1)]
  return chosen === undefined
    ? own
    : { variant: chosen.variant, isFlipped: chosen.isFlipped === true, look: null }
}

/** A path of the eyes as an element, painted with the color given; none where the eyes have no such shape. */
function eyePaths(path: string, fill: string): MarkupNode[] {
  return path === '' ? [] : [element('path', { d: path, fill, 'fill-rule': 'evenodd' })]
}

/** Where the iris of the eye on a side of a variant of the eyes is; none for an eye that has no iris. */
export function spotOf(variant: string, side: 'left' | 'right'): IrisSpot | null {
  const art = variantOf('eyes', variant)?.art
  return (art === undefined ? undefined : humanEyeArt[art])?.spots[side] ?? null
}

/**
 * One drawing of the eyes, as a tree of elements from the art of the eyes of the faces of people:
 * the white of the eye, the iris with the gleam in it, and over them the eyeline, which is black,
 * the color of the eyes naming the iris alone. The iris is cut by the shape of the whole eye (the
 * socket), wherever it looks. A mood change closes the eyes (while their look changes) and a blink
 * closes them for a moment, both as the groups around them; the gaze moves the iris alone (the group
 * `human-face-gaze`), and so does a look up or down (the group `human-face-look`). The eyeline
 * is drawn in a group of its own (the group `human-face-lid`), which follows a small share of
 * the gaze, so that it gives a little where the iris presses past it. `clipId` is the id that
 * the shape that cuts the iris is given, which is the own of the drawing. An iris that comes
 * from another eye settles in (the group `human-face-settle`, which starts where the other iris
 * was, see `EyeLayerOptions`).
 */
export function eyeLayer(
  art: string,
  clipId: string,
  { isFlipped, hasIris, settleAt }: EyeLayerOptions,
): MarkupNode[] {
  const eyes = humanEyeArt[art]
  if (eyes === undefined) return []
  const gaze = element('g', { class: 'human-face-gaze' }, [
    ...eyePaths(eyes.iris, placeholderOf('eyes')),
    ...eyePaths(eyes.shine, 'white'),
  ])
  const settle =
    settleAt === undefined
      ? gaze
      : element(
          'g',
          {
            class: 'human-face-settle',
            style: `transform-origin: ${String(settleAt.x)}px ${String(settleAt.y)}px`,
          },
          [gaze],
        )
  const looked = element('g', { class: 'human-face-look' }, [settle])
  // The iris stays in the eye: it is cut by the shape of the whole eye wherever it looks.
  const iris =
    eyes.socket === ''
      ? [looked]
      : [
          element('clipPath', { id: clipId }, [element('path', { d: eyes.socket })]),
          element('g', { 'clip-path': `url(#${clipId})` }, [looked]),
        ]
  const flip = isFlipped ? { transform: `translate(0 ${String(eyesMiddleY * 2)}) scale(1 -1)` } : {}
  // The eyeline is wrapped in a group of its own, which follows a small share of the gaze (see
  // `human-face-lid` in the style sheet): the iris pressing past it nudges it along a little.
  // The eyeline itself is always black: the color of the eyes names the iris alone.
  const lid = eyePaths(eyes.lid, 'black')
  const yielding = lid.length === 0 ? [] : [element('g', { class: 'human-face-lid' }, lid)]
  return [
    element('g', { class: 'human-face-cover' }, [
      element('g', { class: 'human-face-blink' }, [
        element('g', flip, [
          ...eyePaths(eyes.white, 'white'),
          ...yielding,
          ...(hasIris ? iris : []),
        ]),
      ]),
    ]),
  ]
}
