'use client'

import { createContext, useContext } from 'react'

/** The two layouts of the work area: the chat with its island, or the playground with the stack pinned open. */
export type WorkMode = 'chat' | 'playground'

/** What the work area tells the parts inside it about its mode. */
export interface WorkModeValue {
  mode: WorkMode
  /** Puts the area in its other mode. */
  toggle: () => void
}

// Null where no work area sits around, which is a wiring mistake of the page.
export const WorkModeContext = createContext<WorkModeValue | null>(null)

/** The mode of the work area, chosen by the button under its prompt. */
export function useWorkMode(): WorkModeValue {
  const value = useContext(WorkModeContext)
  if (value === null) throw new Error('useWorkMode needs the work area around it')
  return value
}
