'use client'

import { cn } from 'cn'

import type { LatestStepNote } from '@/modules/activity/entities'
import { FloatingSurface } from '@/shared/components/ui/floating-surface'
import type { TransientHold } from '@/shared/lib/transient'

import { StepNoteLine } from '../../entries/StepNoteLine'

interface StepNoteCardProps {
  /** The latest note of the work of the run; none before the work has said anything. */
  note: LatestStepNote | null
  /** What holds the island while it is read: the place that shows it passes its own. */
  hold?: TransientHold | undefined
  /** Closes the island at once, by the Escape key. */
  onEscape?: (() => void) | undefined
  className?: string
}

/**
 * The latest note of the work of the run, held in an island of its own: it shows as the line of
 * the chat it comes from, with the mark of its kind. The place that shows it says how long it
 * stays and what holds it.
 */
export function StepNoteCard({ note, hold, onEscape, className }: StepNoteCardProps) {
  if (note === null) return null

  return (
    <FloatingSurface
      placement="inline"
      material="glass"
      size="sm"
      role="status"
      className={cn('w-fit max-w-full', className)}
      onKeyDown={(event) => {
        if (event.key === 'Escape') onEscape?.()
      }}
      {...hold}
    >
      <StepNoteLine note={note.note} inProgress={note.isInProgress} />
    </FloatingSurface>
  )
}
