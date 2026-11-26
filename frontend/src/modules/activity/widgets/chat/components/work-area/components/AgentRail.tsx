'use client'

import { cn } from 'cn'
import { Fragment, useRef, useState } from 'react'

import type { Run } from '@/modules/run/entities'
import { AnimatedSize, Fisheye } from '@/shared/components/animation'
import { AgentFace } from '@/shared/components/face'
import { Button } from '@/shared/components/ui/button'
import { FloatingSurface } from '@/shared/components/ui/floating-surface'
import { Popover, PopoverTrigger } from '@/shared/components/ui/popover'
import { ScrollArea } from '@/shared/components/ui/scroll-area'

import { useCurrentWorkAgent, useWorkAgents } from '../hooks/useWorkAgents'
import { agentCardCloseMs, agentCardOpenMs, workAreaMessages } from '../work-area.constants'
import type { WorkAgent } from '../work-area.types'
import { AgentCard } from './AgentCard'

interface AgentRailProps {
  run: Run | null
  projectId: string
  /** The area holds the rail open, as the playground does; on its own it opens on a pointer over it. */
  isPinned: boolean
}

/**
 * The rail of the agents of the workflows, at the top left of the work area under the status of the
 * run. Closed, it is one face, the agent at work now; a pointer over it, or the area holding it
 * open, widens it into every agent of the two workflows, the requirements workflow first and the
 * one that answers a message about the app after a line, in a column that keeps its own length and
 * scrolls. A pointer over a face opens its card, where the user chooses the model it runs on and
 * how hard it thinks.
 */
export function AgentRail({ run, projectId, isPinned }: AgentRailProps) {
  const agents = useWorkAgents()
  const current = useCurrentWorkAgent(run, projectId, agents)
  // How hard an agent thinks, which the user chose for it; no endpoint takes it yet, so the rail
  // keeps it while the page is open.
  const [efforts, setEfforts] = useState<Record<string, string | null>>({})
  const [isHovered, setIsHovered] = useState(false)
  const isExpanded = isPinned || isHovered

  if (agents.main.length === 0 && agents.assistance.length === 0) return null

  const closed = current === undefined ? [] : [current]
  const shown = isExpanded ? [...agents.main, ...agents.assistance] : closed

  return (
    <FloatingSurface
      as="nav"
      aria-label={workAreaMessages.rail}
      material="mist"
      size="none"
      className="group rounded-lg p-1.5"
      onPointerEnter={() => {
        setIsHovered(true)
      }}
      onPointerLeave={() => {
        setIsHovered(false)
      }}
    >
      <AnimatedSize>
        <ScrollArea className={cn(isExpanded && 'h-72')}>
          {/* The faces magnify under the pointer as the icons of the dock of macOS do; each item
              keeps its place, so the rail keeps its shape and its length. */}
          <Fisheye className="flex flex-col items-center gap-1">
            {shown.map((agent) => (
              <Fragment key={agent.role}>
                {/* The agents of the two workflows sit apart by a line: the ones that work on the
                    project above, the one that answers a message about the app under. */}
                {agent === agents.assistance[0] && (
                  <span aria-hidden className="my-2 h-px w-6 bg-foreground/15" />
                )}
                <div data-fisheye-item>
                  <AgentButton
                    agent={agent}
                    isActive={agent.role === current?.role}
                    effort={efforts[agent.role] ?? null}
                    onChooseEffort={(effort) => {
                      setEfforts((before) => ({ ...before, [agent.role]: effort }))
                    }}
                  />
                </div>
              </Fragment>
            ))}
          </Fisheye>
        </ScrollArea>
      </AnimatedSize>
    </FloatingSurface>
  )
}

interface AgentButtonProps {
  agent: WorkAgent
  /** The agent at work now, which the rail marks while it is open. */
  isActive?: boolean
  effort: string | null
  onChooseEffort: (effort: string | null) => void
}

/** How the face of an agent shows by its state: the agent at work now stands out from the rest. */
const faceForms = {
  idle: { variant: 'ghost' as const, color: 'neutral' as const },
  active: { variant: 'soft' as const, color: 'primary' as const },
}

/**
 * The face of one agent of the rail. A pointer that rests on the face opens its card, and the card
 * stays while the pointer is on it, wherever it came from; it closes a moment after the pointer has
 * left. A click opens the card at once, for a touch, and so does the keyboard with the trigger
 * itself.
 */
function AgentButton({ agent, isActive = false, effort, onChooseEffort }: AgentButtonProps) {
  const form = faceForms[isActive ? 'active' : 'idle']
  const [isOpen, setOpen] = useState(false)
  const openTimer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)
  const closeTimer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)

  const clearTimers = () => {
    clearTimeout(openTimer.current)
    clearTimeout(closeTimer.current)
  }
  const openNow = () => {
    clearTimers()
    setOpen(true)
  }
  const closeNow = () => {
    clearTimers()
    setOpen(false)
  }
  // The card opens after a rest on the face, and closes a moment after the pointer has left, so
  // that a pointer aimed at the card reaches it while it is still open.
  const rest = () => {
    clearTimeout(closeTimer.current)
    openTimer.current = setTimeout(openNow, agentCardOpenMs)
  }
  const depart = () => {
    clearTimeout(openTimer.current)
    closeTimer.current = setTimeout(closeNow, agentCardCloseMs)
  }

  return (
    <Popover open={isOpen} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <Button
          type="button"
          variant={form.variant}
          color={form.color}
          size="icon-lg"
          aria-label={agent.label}
          aria-pressed={isActive}
          onPointerEnter={rest}
          onPointerLeave={depart}
        >
          <AgentFace seed={agent.role} size="default" />
        </Button>
      </PopoverTrigger>
      {/* The pointer over the card holds it open, wherever it came from; leaving it lets it close. */}
      <AgentCard
        agent={agent}
        effort={effort}
        onChooseEffort={onChooseEffort}
        onClose={closeNow}
        onPointerEnter={clearTimers}
        onPointerLeave={depart}
      />
    </Popover>
  )
}
