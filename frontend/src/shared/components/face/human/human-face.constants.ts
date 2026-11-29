import definition from '@dicebear/styles/lorelei.json' with { type: 'json' }

import catalog from './faces.catalog.json' with { type: 'json' }
import type { FaceCatalog } from './human-face.types'

/** The catalog of the faces of people: every part, variant and token that a face may name. */
export const faceCatalog: FaceCatalog = catalog

/** The art of the plain look: the definition that draws a face from the ids of the variants. */
export const faceArt = definition

/** The palette of black lines on white: a face is drawn in it only when it asks for it by name. */
export const monochromePalette = 'ink'

/**
 * The part of the picture that the face shows, as the corner and the side of a square in the units
 * of the art: the head and the hair, close up, without the shoulders below.
 */
export const faceCrop = '0 0 980 980'
