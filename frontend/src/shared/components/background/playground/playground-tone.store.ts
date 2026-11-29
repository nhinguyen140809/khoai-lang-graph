import { create } from 'zustand'

import type { Tone } from '@/shared/lib/tone'

/** The color that the playground on screen takes; none leaves it in its own colors. */
export const usePlaygroundToneStore = create<{ tone: Tone | null }>()(() => ({ tone: null }))
