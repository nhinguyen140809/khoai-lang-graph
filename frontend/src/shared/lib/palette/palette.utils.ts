import { hashOf, stirred } from '@/shared/lib/seed'

import { paletteColors } from './palette.constants'

/**
 * The color of a text, the same each time: one of the colors given, the palette of the interface
 * unless others are. The caller decides what counts as the text and which colors are allowed.
 */
export function colorOf(text: string, colors: readonly string[] = paletteColors): string {
  const color = colors[stirred(hashOf(text)) % colors.length]
  if (color === undefined) throw new Error('No color to take')
  return color
}
