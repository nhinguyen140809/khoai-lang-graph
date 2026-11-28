'use client'

import { useEffect, useEffectEvent, useRef } from 'react'

interface CountdownOptions {
  /** What the time is counted for; null counts nothing, and a new one starts over. */
  id: string | null
  /** How long the whole count takes, in milliseconds. */
  ms: number
  /** Whether the count stands still, as it does while what it counts for is held. */
  isPaused: boolean
  /** The least time that is left once a pause ends, in milliseconds. */
  leastAfterPauseMs: number
  onEnd: () => void
}

/** What is left of the count of one thing, and whether a pause has stopped it. */
interface Count {
  id: string
  leftMs: number
  hasPaused: boolean
}

/**
 * Counts down the time of one thing and says when it has ended. A pause keeps what is left, which
 * runs with at least a moment more once the pause ends. The count also stands still while the page
 * that holds it is hidden, and runs what is left when it is shown again.
 */
export function useCountdown({ id, ms, isPaused, leastAfterPauseMs, onEnd }: CountdownOptions) {
  const count = useRef<Count | null>(null)
  const end = useEffectEvent(onEnd)

  useEffect(() => {
    if (id === null) {
      count.current = null
      return
    }
    if (count.current?.id !== id) count.current = { id, leftMs: ms, hasPaused: false }
    const current = count.current
    if (isPaused) {
      current.hasPaused = true
      return
    }
    if (current.hasPaused) {
      current.leftMs = Math.max(current.leftMs, leastAfterPauseMs)
      current.hasPaused = false
    }
    const startedAt = Date.now()
    const timer = setTimeout(() => {
      end()
    }, current.leftMs)
    return () => {
      clearTimeout(timer)
      current.leftMs -= Date.now() - startedAt
    }
  }, [id, ms, isPaused, leastAfterPauseMs])
}
