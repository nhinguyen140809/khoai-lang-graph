import type { Tone } from '@/shared/lib/tone'

/**
 * How much of the tint of the theme each tone takes, by day and by night, from 0 to 1; a tone left
 * out leaves the playground in its own colors.
 */
export type PlaygroundTints = Partial<Record<Tone, { light: number; dark: number }>>
