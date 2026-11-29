'use client'

import { useMemo } from 'react'

import { type LatestStepNote, latestStepNoteOf } from '@/modules/activity/entities'
import { type Run, useRunSteps } from '@/modules/run/entities'

/**
 * The latest note of the work of the run on screen: the same steps the chat reads, their notes
 * taken from their end. The agent on the stage of the playground says it while the chat is
 * closed, so that the playground still says what the work is doing. It is undefined while the steps load, and
 * null when the work has said nothing.
 */
export function useLatestStepNote(run: Run | null): LatestStepNote | null | undefined {
  const steps = useRunSteps(run?.id ?? '', { isEnabled: run !== null })
  const isLoading = run !== null && steps.isPending
  return useMemo(
    () =>
      isLoading
        ? undefined
        : latestStepNoteOf(steps.data?.pages.flatMap(({ items }) => items) ?? [], run),
    [isLoading, steps.data, run],
  )
}
