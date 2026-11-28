import type { MarkupNode } from '@/shared/lib/markup'
import { hashOf } from '@/shared/lib/seed'

import { partOf } from '../catalog/catalog.utils'
import type { FaceSpec } from '../human-face.types'
import { layerOf } from '../markup/markup.utils'

/** The eyebrows a face has: the ones its spec names, or some by its seed. */
export function eyebrowsOf(seed: string, spec: FaceSpec | null | undefined): string {
  const variants = partOf('eyebrows')?.variants ?? []
  const named = spec?.parts.eyebrows
  if (named !== undefined && named !== null && variants.some(({ key }) => key === named)) {
    return named
  }
  return variants[hashOf(`${seed}:eyebrows`) % variants.length]?.key ?? ''
}

/** One drawing of the eyebrows, as a tree of elements from the art of the eyebrows, painted with the stand-in color of its role. */
export function eyebrowLayer(art: string): MarkupNode[] {
  return layerOf('eyebrows', art)
}
