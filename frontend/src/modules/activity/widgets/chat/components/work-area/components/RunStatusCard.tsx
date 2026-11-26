'use client'

import { useState } from 'react'

import {
  isStageStatusInProgress,
  type Run,
  stageNowOf,
  type StageProgress,
  useStageProgress,
  useStageStatusLook,
} from '@/modules/run/entities'
import { AnimatedSize } from '@/shared/components/animation'
import { ColoredText } from '@/shared/components/ui/colored-text'
import { FloatingSurface } from '@/shared/components/ui/floating-surface'
import { SegmentedProgress, SegmentedProgressItem } from '@/shared/components/ui/segmented-progress'

import { workAreaMessages } from '../work-area.constants'

interface RunStatusCardProps {
  run: Run | null
  projectId: string
  /** The area holds the card open, as the playground does; on its own it opens on a pointer over it. */
  isPinned: boolean
}

/** What the card takes in each of its forms: the surface follows the size of the form, and the card says on itself which form it is in. */
const cardForms = {
  closed: { size: 'default' as const, isExpanded: undefined },
  expanded: { size: 'lg' as const, isExpanded: true as const },
}

/**
 * The status of the run in the stack: the bar of one segment for each stage of the workflow, and,
 * under it, the stage the run is at, bold and in the color of its status. The status itself, small
 * and quiet under the title, is of the open form alone: a pointer over the card, or the area
 * holding it open, widens it and brings the line in, over the size the card holds: the surface
 * takes the size of the form it is in, small while closed, with its radius and padding following.
 * It shows nothing until the stages load.
 */
export function RunStatusCard({ run, projectId, isPinned }: RunStatusCardProps) {
  const progress = useStageProgress(run, projectId)
  const stages = progress.state === 'success' ? progress.stages : []
  const current = stageNowOf(stages)
  const look = useStageStatusLook(current?.status ?? 'not_started')
  const [isHovered, setIsHovered] = useState(false)
  const form = cardForms[isPinned || isHovered ? 'expanded' : 'closed']
  if (current === undefined) return null

  return (
    <FloatingSurface
      material="glass"
      size={form.size}
      className="group transition-all duration-200 ease-out motion-reduce:transition-none"
      onPointerEnter={() => {
        setIsHovered(true)
      }}
      onPointerLeave={() => {
        setIsHovered(false)
      }}
      data-expanded={form.isExpanded}
    >
      <AnimatedSize>
        <div className="w-52 group-data-[expanded]:w-72">
          <SegmentedProgress label={workAreaMessages.progress} className="h-7">
            {stages.map((stage) => (
              <Segment key={stage.key} stage={stage} />
            ))}
          </SegmentedProgress>
          {/* The stage the run is at, bold and in the color of its status, reads in the small form
              too; the status itself, small and quiet under it, comes with the open one. */}
          <div className="flex flex-col gap-0.5">
            <ColoredText color={look.tone} className="truncate text-sm font-semibold">
              {current.title}
            </ColoredText>
            <span className="hidden text-xs text-muted-foreground group-data-[expanded]:block">
              {look.label}
            </span>
          </div>
        </div>
      </AnimatedSize>
    </FloatingSurface>
  )
}

/** One stage of the bar: the color of its status, quiet before it begins, breathing while it runs. */
function Segment({ stage }: { stage: StageProgress }) {
  const look = useStageStatusLook(stage.status)

  return (
    <SegmentedProgressItem
      label={`${stage.title}, ${look.label}`}
      tone={look.tone}
      isQuiet={look.isNotStarted}
      isLive={isStageStatusInProgress(stage.status)}
    />
  )
}
