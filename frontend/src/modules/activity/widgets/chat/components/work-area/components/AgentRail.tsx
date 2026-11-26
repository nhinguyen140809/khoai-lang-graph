'use client'

import { useRef, useState } from 'react'

import type { Run } from '@/modules/run/entities'
import { AnimatedSize } from '@/shared/components/animation'
import { AgentFace } from '@/shared/components/face'
import { Button } from '@/shared/components/ui/button'
import { FloatingSurface } from '@/shared/components/ui/floating-surface'
import { Popover, PopoverTrigger } from '@/shared/components/ui/popover'
import { ScrollArea } from '@/shared/components/ui/scroll-area'

import { useCurrentWorkAgent, useWorkAgents } from '../hooks/useWorkAgents'
import { useWorkMode } from '../hooks/useWorkMode'
import { agentCardCloseMs, agentCardOpenMs, workAreaMessages } from '../work-area.constants'
import type { WorkAgent, WorkAgentChoice } from '../work-area.types'
import { AgentCard } from './AgentCard'

/** What an agent the user has not chosen for runs on: the default of the server, at its own effort. */
const noChoice: WorkAgentChoice = { model: null, effort: null }

/**
 * The rail of the agents of the workflows, at the top left of the work area under the status of the
 * run. Closed, it is one face, the agent at work now; a pointer over it, or the playground mode,
 * opens the whole rail: every agent of the two workflows in a column that keeps its own length and
 * scrolls, the requirements workflow first and the one that answers a message about the app after.
 * A pointer over a face opens its card, where the user chooses the model it runs on and how hard
 * it thinks.
 */
export function AgentRail({ run, projectId }: { run: Run | null; projectId: string }) {
  const { mode } = useWorkMode()
  const agents = useWorkAgents()
  const current = useCurrentWorkAgent(run, projectId, agents)
  // What the user has chosen for each agent, which no endpoint stores yet, so the rail keeps it.
  const [choices, setChoices] = useState<Record<string, WorkAgentChoice>>({})

  if (agents.main.length === 0 && agents.assistance.length === 0) return null

  const choiceOf = (role: string) => choices[role] ?? noChoice
  const choose = (role: string, choice: WorkAgentChoice) => {
    setChoices((before) => ({ ...before, [role]: choice }))
  }

  return (
    <FloatingSurface
      as="nav"
      aria-label={workAreaMessages.rail}
      material="mist"
      size="none"
      className="group rounded-lg p-1.5"
      {...(mode === 'playground' ? { 'data-expanded': true } : {})}
    >
      <AnimatedSize>
        <div className="flex flex-col items-center gap-1">
          {/* The agent at work now, the only face while the rail is closed. */}
          <div className="group-hover:hidden group-data-[expanded]:hidden">
            {current !== undefined && (
              <AgentButton
                agent={current}
                isActive
                choice={choiceOf(current.role)}
                onApply={(choice) => {
                  choose(current.role, choice)
                }}
              />
            )}
          </div>
          {/* Every agent of the two workflows, in a column that keeps its own length and scrolls. */}
          <div className="hidden group-hover:block group-data-[expanded]:block">
            <ScrollArea className="h-72">
              <div className="flex flex-col items-center gap-1">
                {agents.main.map((agent) => (
                  <AgentButton
                    key={agent.role}
                    agent={agent}
                    isActive={agent.role === current?.role}
                    choice={choiceOf(agent.role)}
                    onApply={(choice) => {
                      choose(agent.role, choice)
                    }}
                  />
                ))}
                {agents.assistance.length > 0 && (
                  // The agents of the two workflows, apart by a line: the ones that work on the
                  // project above, the one that answers a message about the app under.
                  <span aria-hidden className="my-2 h-px w-6 bg-foreground/15" />
                )}
                {agents.assistance.map((agent) => (
                  <AgentButton
                    key={agent.role}
                    agent={agent}
                    isActive={agent.role === current?.role}
                    choice={choiceOf(agent.role)}
                    onApply={(choice) => {
                      choose(agent.role, choice)
                    }}
                  />
                ))}
              </div>
            </ScrollArea>
          </div>
        </div>
      </AnimatedSize>
    </FloatingSurface>
  )
}

interface AgentButtonProps {
  agent: WorkAgent
  /** The agent at work now, which the rail marks while it is open. */
  isActive?: boolean
  choice: WorkAgentChoice
  onApply: (choice: WorkAgentChoice) => void
}

/** How the face of an agent shows by its state: the agent at work now stands out from the rest. */
const faceForms = {
  idle: { variant: 'ghost' as const, color: 'neutral' as const },
  active: { variant: 'soft' as const, color: 'primary' as const },
}

/**
 * The face of one agent of the rail. A pointer that rests on the face opens its card, and the card
 * stays while the pointer is on it, wherever it came from; it closes a moment after the pointer has
 * left. A click opens the card at once, for a touch, and the keyboard opens it with the trigger
 * itself.
 */
function AgentButton({ agent, isActive = false, choice, onApply }: AgentButtonProps) {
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
        choice={choice}
        onApply={onApply}
        onClose={closeNow}
        onPointerEnter={clearTimers}
        onPointerLeave={depart}
      />
    </Popover>
  )
}
