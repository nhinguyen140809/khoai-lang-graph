'use client'

import { useState } from 'react'

import type { TransientHold } from '../transient.types'

/**
 * Whether something holds an element: a pointer resting on it, or a focus within it. Each of the
 * two holds on its own, so a pointer that passes over does not let go of a focus, and a focus that
 * moves between the parts of the element stays within it. Give `hold` to the element; `release`
 * lets go of both at once, such as when the element leaves without saying so.
 */
export function useHold() {
  const [isPointed, setIsPointed] = useState(false)
  const [isFocused, setIsFocused] = useState(false)

  const hold: TransientHold = {
    onPointerEnter: () => {
      setIsPointed(true)
    },
    onPointerLeave: () => {
      setIsPointed(false)
    },
    onFocus: () => {
      setIsFocused(true)
    },
    onBlur: (event) => {
      if (!event.currentTarget.contains(event.relatedTarget)) setIsFocused(false)
    },
  }
  const release = () => {
    setIsPointed(false)
    setIsFocused(false)
  }

  return { isHeld: isPointed || isFocused, hold, release }
}
