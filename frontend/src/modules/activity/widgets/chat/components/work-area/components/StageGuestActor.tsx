'use client'

import {
  PlaygroundActor,
  PlaygroundSpot,
  useWalker,
  type WalkPace,
} from '@/shared/components/background'
import { HumanFace } from '@/shared/components/face'

import { actorIdOf } from '../stage.utils'
import type { StageGuest, StagePart } from '../work-area.types'

interface StageGuestActorProps {
  projectId: string
  guest: StageGuest
  /** Where it walks, and where it stands at home. */
  part: StagePart
  pace: WalkPace
  /** Whether the chat covers the stage: it keeps still and goes without its name. */
  isCovered: boolean
}

/**
 * The persona that the agent talks with, a head with no body, where it has walked to on the stage.
 * @view user
 */
export function StageGuestActor({ projectId, guest, part, pace, isCovered }: StageGuestActorProps) {
  const spot = useWalker({ id: actorIdOf(projectId, guest.seed), pace, ...part })

  return (
    <PlaygroundSpot spot={spot}>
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
    </PlaygroundSpot>
  )
}
