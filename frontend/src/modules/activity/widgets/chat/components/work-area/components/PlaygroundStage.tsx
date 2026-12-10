'use client'

import type { ReactNode, Ref } from 'react'

import type { Run } from '@/modules/run/entities'
import { Glint } from '@/shared/components/animation'
import {
  PlaygroundActor,
  PlaygroundScene,
  usePlaygroundTone,
  type WalkPace,
} from '@/shared/components/background'
import { useElementSize } from '@/shared/lib/animation'

import { activityChatMessages } from '../../../activity-chat.constants'
import { useStageGuest } from '../hooks/useStageGuest'
import { useStageView } from '../hooks/useStageView'
import { useCurrentWorkAgent, useWorkAgents } from '../hooks/useWorkAgents'
import { stagePartsOf, stageScaleOf, walkPaceOf } from '../stage.utils'
import type { StageGuest, StageLoad, StageView, WorkAgent } from '../work-area.types'
import { StageAgentActor } from './StageAgentActor'
import { StageGuestActor } from './StageGuestActor'

interface PlaygroundStageProps {
  projectId: string
  /** The run on screen, which the stage follows. */
  run: Run | null
  /** Whether the chat covers the stage: it keeps still and says nothing. */
  isCovered: boolean
  /** Whether the actors are out of sight, as under a review that waits in the chat. */
  isHidden?: boolean
  /** How far it is known who is at work. */
  load: StageLoad
}

/**
 * The stage of the playground of a project: the agent of the stage the run is at, large, with what
 * it does drawn around it and what it notes said beside it; the persona it talks with across from
 * it, as in an interview; and the title of the stage under them. They walk about the ground while
 * the work goes on or is over, and stand at home while it waits for the user or has failed. It
 * colors the sky and the ground of the playground behind it by the status of that stage. It keeps
 * its place over the prompt, and what waits above the prompt, such as a review, passes over it; a
 * low window draws its actors smaller. It can be put out of sight while keeping its place.
 * Until it is known who is at work, a glint stands in the place of the agent, and no one does when
 * that could not be loaded, rather than a guess.
 * @view user
 */
export function PlaygroundStage({
  projectId,
  run,
  isCovered,
  isHidden = false,
  load,
}: PlaygroundStageProps) {
  const agent = useCurrentWorkAgent(run, projectId, useWorkAgents())
  const view = useStageView(run, projectId)
  const guest = useStageGuest(view.subjectItemId)
  const { ref, size } = useElementSize<HTMLDivElement>()
  const isReady = load === 'ready'
  usePlaygroundTone(isReady ? view.tone : null)
  const scale = stageScaleOf(size?.height)

  return (
    <StageFrame ref={ref} isHidden={isHidden}>
      {load === 'pending' && !isCovered && <StageGlint />}
      {isReady && agent !== undefined && (
        <div
          className="flex w-full flex-col items-center gap-3 transition-transform duration-500 ease-out motion-reduce:transition-none"
          style={{ transform: `scale(${String(scale)})` }}
        >
          <StageCast
            projectId={projectId}
            agent={agent}
            guest={guest}
            view={view}
            isCovered={isCovered}
            pace={walkPaceOf(run?.status, isCovered)}
            // The cells are as large as the actors are drawn, so a smaller drawing holds more.
            width={size === null ? undefined : size.width / scale}
          />
          {!isCovered && view.caption !== undefined && (
            <p data-slot="playground-caption" className="text-lg font-semibold">
              {view.caption}
            </p>
          )}
        </div>
      )}
    </StageFrame>
  )
}

interface StageCastProps {
  projectId: string
  agent: WorkAgent
  guest: StageGuest | null
  view: StageView
  isCovered: boolean
  pace: WalkPace
  /** The width of the ground they walk, in the pixels they are drawn in; none before it is measured. */
  width: number | undefined
}

/** The actors of the stage, each where it has walked to: the agent, and the persona it talks with. */
function StageCast({ projectId, agent, guest, view, isCovered, pace, width }: StageCastProps) {
  const parts = stagePartsOf(width, guest !== null)

  return (
    <PlaygroundScene>
      <StageAgentActor
        key={agent.role}
        projectId={projectId}
        agent={agent}
        view={view}
        part={parts.agent}
        partner={guest === null ? null : { guest, home: parts.guest.home }}
        pace={pace}
        isCovered={isCovered}
        width={width}
      />
      {guest !== null && (
        <StageGuestActor
          key={guest.seed}
          projectId={projectId}
          guest={guest}
          part={parts.guest}
          pace={pace}
          isCovered={isCovered}
        />
      )}
    </PlaygroundScene>
  )
}

/** The stage before the chat of the project has loaded: a glint where the agent will stand. */
export function PlaygroundLoading() {
  return (
    <StageFrame>
      <StageGlint />
    </StageFrame>
  )
}

/** The place of the stage in the work area: behind what the area holds, over the room of the prompt. */
function StageFrame({
  ref,
  isHidden = false,
  children,
}: {
  ref?: Ref<HTMLDivElement>
  isHidden?: boolean
  children: ReactNode
}) {
  return (
    <div
      ref={ref}
      data-slot="playground-stage"
      data-hidden={isHidden || undefined}
      className="@container pointer-events-none absolute inset-x-0 top-0 bottom-(--work-prompt-room) -z-10 flex flex-col items-center justify-center data-hidden:invisible"
    >
      {children}
    </div>
  )
}

/** What stands for the agent while it is not known who is at work: the glint of work that goes on. */
function StageGlint() {
  return (
    <PlaygroundActor>
      <Glint variant="mesh" className="size-10" aria-label={activityChatMessages.loading} />
    </PlaygroundActor>
  )
}
