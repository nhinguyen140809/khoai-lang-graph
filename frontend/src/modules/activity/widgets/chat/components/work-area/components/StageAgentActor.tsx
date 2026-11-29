'use client'

import { Actor } from '@/shared/components/act'
import {
  PlaygroundActor,
  PlaygroundSpot,
  useSceneSpot,
  useWalker,
  type WalkPace,
} from '@/shared/components/background'
import { AgentFace, FaceName } from '@/shared/components/face'

import { actorIdOf, bubbleSideOf } from '../stage.utils'
import type { StageGuest, StagePart, StageView, WorkAgent } from '../work-area.types'
import { StageBubble } from './StageBubble'

interface StageAgentActorProps {
  projectId: string
  agent: WorkAgent
  view: StageView
  /** Where it walks, and where it stands at home. */
  part: StagePart
  /** The persona it talks with and the home of that one, which what it says keeps clear of; none when it is alone. */
  partner: { guest: StageGuest; home: StagePart['home'] } | null
  pace: WalkPace
  /** Whether the chat covers the stage: it keeps still and says nothing. */
  isCovered: boolean
  /** The width of the ground it walks, in the pixels it is drawn in; none before it is measured. */
  width: number | undefined
}

/**
 * The agent on the stage, where it has walked to: at its work with the acts of it around it, and
 * saying what is new in it on the side that has more room.
 * @view user
 */
export function StageAgentActor({
  projectId,
  agent,
  view,
  part,
  partner,
  pace,
  isCovered,
  width,
}: StageAgentActorProps) {
  const actorId = actorIdOf(projectId, agent.role)
  const spot = useWalker({ id: actorId, pace, ...part })
  // The persona walks by itself; the scene tells where it has got to.
  const partnerSpot = useSceneSpot(
    partner === null ? undefined : actorIdOf(projectId, partner.guest.seed),
  )
  const bubbleSide = bubbleSideOf({
    width,
    agent: spot.cell,
    guest: partnerSpot?.cell ?? partner?.home,
  })
  const hasActs = !isCovered && view.acts.length > 0

  return (
    <PlaygroundSpot spot={spot}>
      <PlaygroundActor
        isStill={isCovered}
        isWalking={spot.isWalking}
        name={
          !isCovered && (
            <FaceName seed={agent.role} className="text-sm font-semibold">
              {agent.label}
            </FaceName>
          )
        }
        bubbleSide={bubbleSide}
        // There while the chat covers the stage too, so that what is said then is known and never shows.
        bubble={
          <StageBubble actorId={actorId} view={view} side={bubbleSide} isCovered={isCovered} />
        }
      >
        {hasActs ? (
          <Actor seed={agent.role} size="2xl" acts={view.acts} />
        ) : (
          <AgentFace seed={agent.role} size="2xl" mood={view.mood} isStill={isCovered} />
        )}
      </PlaygroundActor>
    </PlaygroundSpot>
  )
}
