'use client'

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
import { useHold } from '@/shared/lib/transient'

import { workAreaMessages } from '../work-area.constants'

interface RunStatusCardProps {
  run: Run | null
  projectId: string
  /** The area holds the card open, as the playground does; on its own a pointer or a focus opens it. */
  isPinned: boolean
}

/** What the card takes in each of its forms: the surface follows the size of the form, and the card says on itself which form it is in. */
const cardForms = {
  closed: { size: 'default' as const, isExpanded: undefined },
  expanded: { size: 'lg' as const, isExpanded: true as const },
}

/**
 * The status of the run in the stack: the bar of one segment for each stage of the workflow, and,
 * under it, the stage the run is at, bold and in the color of its status. The status in words,
 * small and quiet under the title, shows in the open form; the closed one keeps it for assistive
 * technology, so that the color is not the only thing that says it. The card opens while the area
 * holds it open, or while a pointer or a focus is on it, and takes a wider size with it. It shows
 * nothing until the stages load.
 */
export function RunStatusCard({ run, projectId, isPinned }: RunStatusCardProps) {
  const progress = useStageProgress(run, projectId)
  const stages = progress.state === 'success' ? progress.stages : []
  const current = stageNowOf(stages)
  const look = useStageStatusLook(current?.status ?? 'not_started')
  const { isHeld, hold } = useHold()
  const form = cardForms[isPinned || isHeld ? 'expanded' : 'closed']
  if (current === undefined) return null

  return (
    <FloatingSurface
      material="glass"
      size={form.size}
      className="group transition-all duration-200 ease-out outline-none focus-visible:ring-2 focus-visible:ring-ring/50 motion-reduce:transition-none"
      role="group"
      aria-label={workAreaMessages.status}
      tabIndex={0}
      data-expanded={form.isExpanded}
      {...hold}
    >
      <AnimatedSize>
        <div className="w-52 group-data-[expanded]:w-72">
          <SegmentedProgress label={workAreaMessages.progress} className="h-7">
            {stages.map((stage) => (
              <Segment key={stage.key} stage={stage} />
            ))}
          </SegmentedProgress>
          <div className="flex flex-col gap-0.5">
            <ColoredText color={look.tone} className="truncate text-sm font-semibold">
              {current.title}
            </ColoredText>
            <span className="sr-only text-xs text-muted-foreground group-data-[expanded]:not-sr-only">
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
