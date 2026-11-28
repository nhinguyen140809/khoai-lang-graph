import { type ReactNode, useMemo } from 'react'

import { renderMarkup } from '@/shared/lib/markup'

import { backgroundOf } from '../catalog/catalog.utils'
import type { FaceSpec } from '../human-face.types'
import { drawFace } from '../markup/drawing.utils'
import { eyebrowsSlotId, eyesSlotId, mouthSlotId } from '../markup/markup.utils'

/**
 * The picture of a face, drawn again only when the seed or the spec changes, and what paints the
 * background behind it. The renderers make the eyes, the mouth and the eyebrows, standing in the
 * places that the art gives them (see `renderMarkup`); the picture is made again when they change
 * their minds, which they should only when the parts do.
 */
export function useHumanFaceArt(
  seed: string,
  spec: FaceSpec | null | undefined,
  renderers: {
    eyes: (place: string | undefined) => ReactNode
    mouth: (place: string | undefined) => ReactNode
    eyebrows: (place: string | undefined) => ReactNode
  },
): { picture: ReactNode; background: string } {
  const { eyes, mouth, eyebrows } = renderers
  const picture = useMemo(
    () =>
      renderMarkup(drawFace(seed, spec), {
        [eyesSlotId]: eyes,
        [mouthSlotId]: mouth,
        [eyebrowsSlotId]: eyebrows,
      }),
    [seed, spec, eyes, mouth, eyebrows],
  )
  return { picture, background: backgroundOf(seed, spec) }
}
