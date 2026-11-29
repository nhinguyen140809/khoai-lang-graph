'use client'

import { cn } from 'cn'
import { useMemo } from 'react'

import type { LatestStepNote } from '@/modules/activity/entities'
import { CalloutSlot } from '@/shared/components/callout'
import { createCalloutStore, useCallout, useCalloutPublisher } from '@/shared/lib/callout'
import { readingMsOf } from '@/shared/lib/transient'

import type { BubbleSide, StageView } from '../work-area.types'
import { StepNoteCard } from './StepNoteCard'

/** The callouts of the bubble of the agent on the stage: the notes of its work. */
const stageCallouts = createCalloutStore()

interface StageBubbleProps {
  /** The id of the actor that speaks, which tells its notes from those of another. */
  actorId: string
  view: StageView
  /** The side of the actor it stands at, which it is shaped to come from. */
  side: BubbleSide
  /** Whether the chat covers the stage: nothing is said. */
  isCovered: boolean
}

/**
 * What the agent says, shaped as a message that comes from its side: each new note of its work,
 * for as long as it reads, and the status that holds the work up for as long as it does.
 * @view user
 */
export function StageBubble({ actorId, view, side, isCovered }: StageBubbleProps) {
  const { note, line } = view
  const callout = useMemo(() => {
    if (note === null) return null
    return {
      id: `${actorId}:${note.note.created_at}`,
      readMs: readingMsOf(note.note.text),
      content: <StageNote note={note} side={side} />,
    }
  }, [actorId, note, side])
  useCalloutPublisher(stageCallouts, callout)
  const status =
    isCovered || line === undefined ? null : (
      <span
        className={cn(
          'inline-block border border-foreground/10 surface-frost px-4 py-2 text-sm',
          shapeOf(side),
        )}
      >
        {line}
      </span>
    )

  return (
    // A bubble is not clipped to its box, so that its shadow shows around it.
    <CalloutSlot
      store={stageCallouts}
      holder={status}
      isLive={!isCovered}
      className="overflow-visible"
    />
  )
}

/** The note that shows, held while it is read. */
function StageNote({ note, side }: { note: LatestStepNote; side: BubbleSide }) {
  const callout = useCallout()

  return (
    <StepNoteCard
      note={note}
      hold={callout?.hold}
      onEscape={callout?.dismiss}
      className={cn('max-h-48 overflow-y-auto text-sm', shapeOf(side))}
    />
  )
}

/** The corners of a message that comes from a side of the actor. */
function shapeOf(side: BubbleSide): string {
  return cn('rounded-2xl', side === 'right' ? 'rounded-bl-sm' : 'rounded-br-sm')
}
