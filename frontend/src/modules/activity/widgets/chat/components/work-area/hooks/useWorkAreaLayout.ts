'use client'

import type { WorkMode } from '@/shared/routes'

import { useReaderBeside } from './useReaderBeside'
import { useWorkMode } from './useWorkMode'

/** How the work area lays the parts that float in it: where they sit, and whether there is room for them. */
export interface WorkAreaLayout {
  /** How far a part sits from the corner of the area. */
  offset: 'none' | 'sm'
  /** Whether the room around the parts is theirs, so that they hold themselves open. */
  hasRoom: boolean
}

/** Where the parts of the area sit, by the mode of it: the island of the chat draws them in a little, as within its frame; the playground has them flush with the corner. */
const placesOfMode: Record<WorkMode, WorkAreaLayout['offset']> = {
  chat: 'sm',
  playground: 'none',
}

/**
 * The layout of the work area, told in the words of the parts that float in it, which know
 * nothing of what the layout is made of: where they sit, by the mode of the area, and whether the
 * room around them is theirs. The playground alone leaves it to them; the reader beside shares it,
 * and the island of the chat takes it whole.
 */
export function useWorkAreaLayout(): WorkAreaLayout {
  const { mode } = useWorkMode()
  const isReaderBeside = useReaderBeside()

  return { offset: placesOfMode[mode], hasRoom: mode === 'playground' && !isReaderBeside }
}
