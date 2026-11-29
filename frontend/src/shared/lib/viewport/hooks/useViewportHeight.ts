'use client'

import { useSyncExternalStore } from 'react'

const subscribe = (onChange: () => void) => {
  window.addEventListener('resize', onChange)
  return () => {
    window.removeEventListener('resize', onChange)
  }
}

/** The height of the window, in pixels; null while the page renders on the server. */
export function useViewportHeight(): number | null {
  return useSyncExternalStore(
    subscribe,
    () => window.innerHeight,
    () => null,
  )
}
