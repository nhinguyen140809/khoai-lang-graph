'use client'

import { type PointerEvent, useEffect, useRef } from 'react'

import { isHoveringPointer } from '../hover-intent.utils'

interface HoverIntentOptions {
  onOpenChange: (isOpen: boolean) => void
  /** How long the pointer rests on the trigger before what it holds opens, in milliseconds. */
  openMs: number
  /** How long it stays after the pointer has left, so that the pointer can reach it, in milliseconds. */
  closeMs: number
}

/**
 * Opens what a trigger holds once a pointer rests on the trigger, keeps it while the pointer is on
 * either of the two, and closes it a moment after the pointer has left. Give `trigger` to the
 * element that opens it, and `surface` to what opens. A finger or a pen that taps leaves as it
 * lifts, which says nothing of where the user looks, so it is left to the click of the trigger.
 * The timers go with the caller.
 */
export function useHoverIntent({ onOpenChange, openMs, closeMs }: HoverIntentOptions) {
  const openTimer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)
  const closeTimer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)

  const clearTimers = () => {
    clearTimeout(openTimer.current)
    clearTimeout(closeTimer.current)
  }
  useEffect(
    () => () => {
      clearTimeout(openTimer.current)
      clearTimeout(closeTimer.current)
    },
    [],
  )

  const change = (isOpen: boolean) => {
    clearTimers()
    onOpenChange(isOpen)
  }
  const rest = (event: PointerEvent) => {
    if (!isHoveringPointer(event.pointerType)) return
    clearTimers()
    openTimer.current = setTimeout(() => {
      change(true)
    }, openMs)
  }
  const stay = (event: PointerEvent) => {
    if (isHoveringPointer(event.pointerType)) clearTimers()
  }
  const depart = (event: PointerEvent) => {
    if (!isHoveringPointer(event.pointerType)) return
    clearTimers()
    closeTimer.current = setTimeout(() => {
      change(false)
    }, closeMs)
  }

  return {
    trigger: { onPointerEnter: rest, onPointerLeave: depart },
    surface: { onPointerEnter: stay, onPointerLeave: depart },
  }
}
