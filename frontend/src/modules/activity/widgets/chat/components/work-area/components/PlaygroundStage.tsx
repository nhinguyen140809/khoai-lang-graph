'use client'

import type { ReactNode, Ref } from 'react'

import type { Run } from '@/modules/run/entities'
import { Actor } from '@/shared/components/act'
import { Glint } from '@/shared/components/animation'
import { PlaygroundActor, usePlaygroundTone } from '@/shared/components/background'
import { AgentFace, FaceName, HumanFace } from '@/shared/components/face'
import { useElementSize } from '@/shared/lib/animation'

import { activityChatMessages } from '../../../activity-chat.constants'
import { useStageGuest } from '../hooks/useStageGuest'
import { useStageView } from '../hooks/useStageView'
import { useCurrentWorkAgent, useWorkAgents } from '../hooks/useWorkAgents'
import { stageScaleOf } from '../stage.utils'
import type { BubbleSide, StageGuest, StageLoad, StageView, WorkAgent } from '../work-area.types'
import { StageBubble } from './StageBubble'

interface PlaygroundStageProps {
  projectId: string
  /** The run on screen, which the stage follows. */
  run: Run | null
  /** Whether the chat covers the stage: it keeps still and says nothing. */
  isCovered: boolean
  /** How far it is known who is at work. */
  load: StageLoad
}

/**
 * The stage of the playground of a project: the agent of the stage the run is at, large in the
 * middle, with what it does drawn around it and what it notes said over its head; the persona it
 * talks with beside it, as in an interview; and the title of the stage under them. It colors the
 * sky and the ground of the playground behind it by the status of that stage. It keeps its place over the prompt, and what
 * waits above the prompt, such as a review, passes over it; a low window draws its actors smaller.
 * Until it is known who is at work, a glint stands in the place of the agent, and no one does when
 * that could not be loaded, rather than a guess.
 * @view user
 */
export function PlaygroundStage({ projectId, run, isCovered, load }: PlaygroundStageProps) {
  const agent = useCurrentWorkAgent(run, projectId, useWorkAgents())
  const view = useStageView(run, projectId)
  const guest = useStageGuest(view.subjectItemId)
  const { ref, size } = useElementSize<HTMLDivElement>()
  const isReady = load === 'ready'
  usePlaygroundTone(isReady ? view.tone : null)

  return (
    <StageFrame ref={ref}>
      {load === 'pending' && !isCovered && <StageGlint />}
      {isReady && agent !== undefined && (
        <div
          className="flex flex-col items-center gap-3 transition-transform duration-500 ease-out motion-reduce:transition-none"
          style={{ transform: `scale(${String(stageScaleOf(size?.height))})` }}
        >
          <div className="flex items-end gap-16 max-sm:gap-4">
            <StageAgent
              key={agent.role}
              actorId={`${projectId}:${agent.role}`}
              agent={agent}
              view={view}
              isCovered={isCovered}
              // The persona stands on the right, so the agent speaks to the left then.
              bubbleSide={guest === null ? 'right' : 'left'}
            />
            {guest !== null && (
              <StageGuestActor key={guest.seed} guest={guest} isCovered={isCovered} />
            )}
          </div>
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

/** The stage before the chat of the project has loaded: a glint where the agent will stand. */
export function PlaygroundLoading() {
  return (
    <StageFrame>
      <StageGlint />
    </StageFrame>
  )
}

/** The place of the stage in the work area: behind what the area holds, over the room of the prompt. */
function StageFrame({ ref, children }: { ref?: Ref<HTMLDivElement>; children: ReactNode }) {
  return (
    <div
      ref={ref}
      data-slot="playground-stage"
      className="@container pointer-events-none absolute inset-x-0 top-0 bottom-(--work-prompt-room) -z-10 flex flex-col items-center justify-center"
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

interface StageAgentProps {
  /** The id of the agent among the actors, which its notes are told by. */
  actorId: string
  agent: WorkAgent
  view: StageView
  isCovered: boolean
  bubbleSide: BubbleSide
}

/** The agent on the stage: at its work with the acts of it around it, and saying what is new in it. */
function StageAgent({ actorId, agent, view, isCovered, bubbleSide }: StageAgentProps) {
  const hasActs = !isCovered && view.acts.length > 0

  return (
    <PlaygroundActor
      isStill={isCovered}
      name={
        !isCovered && (
          <FaceName seed={agent.role} className="text-sm font-semibold">
            {agent.label}
          </FaceName>
        )
      }
      bubbleSide={bubbleSide}
      // There while the chat covers the stage too, so that what is said then is known and never shows.
      bubble={<StageBubble actorId={actorId} view={view} side={bubbleSide} isCovered={isCovered} />}
    >
      {hasActs ? (
        <Actor seed={agent.role} size="2xl" acts={view.acts} />
      ) : (
        <AgentFace seed={agent.role} size="2xl" mood={view.mood} isStill={isCovered} />
      )}
    </PlaygroundActor>
  )
}

/** The persona that the agent talks with, a head with no body, beside it. */
function StageGuestActor({ guest, isCovered }: { guest: StageGuest; isCovered: boolean }) {
  return (
    <PlaygroundActor
      gait="glide"
      isStill={isCovered}
      name={!isCovered && <span className="text-sm text-muted-foreground">{guest.name}</span>}
    >
      <HumanFace
        seed={guest.seed}
        spec={guest.spec}
        frame="none"
        size="2xl"
        speaking={!isCovered}
        isStill={isCovered}
        // The art looks to the right; turned, it looks at the agent on its left.
        isFlipped
      />
    </PlaygroundActor>
  )
}
