'use client'

import type { PointerEvent } from 'react'
import { useEffect, useEffectEvent, useRef } from 'react'

import { usePrefersReducedMotion } from '@/shared/lib/viewport'

import { fisheyeRestMs } from '../fisheye.constants'
import type { FisheyeAxis } from '../fisheye.types'
import { fisheyeScale, nearestPlace } from '../fisheye.utils'

/** How each axis of a fisheye reads: the place of an item along it, and the place of the pointer. */
const fisheyeAxes = {
  vertical: {
    centerOf: (rect: DOMRect) => rect.top + rect.height / 2,
    focusOf: (event: PointerEvent) => event.clientY,
  },
  horizontal: {
    centerOf: (rect: DOMRect) => rect.left + rect.width / 2,
    focusOf: (event: PointerEvent) => event.clientX,
  },
} as const

interface FisheyeOptions {
  axis: FisheyeAxis
  heldKey: string | undefined
  range: number
  growth: number
}

/**
 * The scales of the items of a fisheye (`Fisheye`), which live on the elements, in the custom
 * property `--fisheye-scale`, so that the pointer moves them with no render. Every item keeps its
 * own size while the user asked for less motion.
 */
export function useFisheye({ axis, heldKey, range, growth }: FisheyeOptions) {
  const ref = useRef<HTMLDivElement>(null)
  const restTimer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)
  const focusRef = useRef<number | null>(null)
  const isReduced = usePrefersReducedMotion()
  const { centerOf, focusOf } = fisheyeAxes[axis]

  const items = () => [...(ref.current?.querySelectorAll<HTMLElement>('[data-fisheye-item]') ?? [])]
  const centersOf = (all: HTMLElement[]) =>
    all.map((item) => centerOf(item.getBoundingClientRect()))
  const setScale = (item: HTMLElement, scale: number) => {
    item.style.setProperty('--fisheye-scale', String(isReduced ? 1 : scale))
  }

  // The wave: the scale of every item, from the place of the pointer among them. Every place is
  // read before any scale is written, for a read between writes would force the browser to
  // recalculate the layout once for each item.
  const scaleItems = (focus: number) => {
    const all = items()
    const centers = centersOf(all)
    all.forEach((item, place) => {
      setScale(item, fisheyeScale(Math.abs(focus - (centers[place] ?? 0)), range, growth))
    })
  }
  // The item that is held open, of all the rail holds: only a named key holds one.
  const isHeld = (item: HTMLElement) => heldKey !== undefined && item.dataset.fisheyeKey === heldKey
  // The item that keeps its growth while the wave rests: the one held open, else the one the
  // pointer rests on.
  const keptItem = () => {
    const all = items()
    if (heldKey !== undefined) return all.find((item) => isHeld(item))
    const focus = focusRef.current
    return focus === null ? undefined : all[nearestPlace(centersOf(all), focus)]
  }
  // The wave folds: the item that keeps its growth grows to its full share, the rest rests.
  const foldItems = () => {
    const kept = keptItem()
    for (const item of items()) {
      setScale(item, item === kept ? 1 + growth : 1)
    }
  }
  // The pointer has left: every item goes back to its size, except the one that is held.
  const settleItems = () => {
    for (const item of items()) {
      if (!isHeld(item)) setScale(item, 1)
    }
  }

  // A hold that comes or goes settles the wave: the held item alone grows while one is held, and
  // everything rests again when it lets go. A rest that was on its way belongs to the hold before.
  const applyHold = useEffectEvent((key: string | undefined) => {
    clearTimeout(restTimer.current)
    if (key === undefined) settleItems()
    else foldItems()
  })
  useEffect(() => {
    applyHold(heldKey)
  }, [heldKey, isReduced])
  useEffect(
    () => () => {
      clearTimeout(restTimer.current)
    },
    [],
  )

  return {
    ref,
    magnify: (event: PointerEvent) => {
      clearTimeout(restTimer.current)
      restTimer.current = setTimeout(foldItems, fisheyeRestMs)
      if (heldKey !== undefined) return
      focusRef.current = focusOf(event)
      scaleItems(focusRef.current)
    },
    settle: () => {
      clearTimeout(restTimer.current)
      settleItems()
    },
  }
}
