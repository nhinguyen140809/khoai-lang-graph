'use client'

import { Fragment, useState } from 'react'

import type { Run } from '@/modules/run/entities'
import { AnimatedSize, Fisheye } from '@/shared/components/animation'
import { AgentFace } from '@/shared/components/face'
import { Button } from '@/shared/components/ui/button'
import { DropdownMenu, DropdownMenuTrigger } from '@/shared/components/ui/dropdown-menu'
import { FloatingSurface } from '@/shared/components/ui/floating-surface'
import { useHoverIntent } from '@/shared/lib/hover-intent'

import { useRailFit } from '../hooks/useRailFit'
import { useCurrentWorkAgent, useWorkAgents } from '../hooks/useWorkAgents'
import { agentMenuCloseMs, agentMenuOpenMs, workAreaMessages } from '../work-area.constants'
import type { WorkAgent } from '../work-area.types'
import { oneFaceForEachRole } from '../work-area.utils'
import { AgentMenu } from './AgentMenu'

interface AgentRailProps {
  run: Run | null
  projectId: string
  /** Whether it is known who is at work; the rail marks no agent until then. */
  isAgentKnown: boolean
}

/**
 * The rail of the agents of the workflows, at the top left of the work area under the status of the
 * run: every agent of the two workflows, the requirements workflow first and the one that answers
 * a message about the app after a line, with the agent at work now marked. A pointer over a face
 * opens its menu, where the user chooses the model it runs on and how hard it thinks. In a window
 * too low for it the rail shrinks, and past its least size it scrolls.
 */
export function AgentRail({ run, projectId, isAgentKnown }: AgentRailProps) {
  const agents = useWorkAgents()
  const current = useCurrentWorkAgent(run, projectId, agents)
  // How hard an agent thinks, which the user chose for it; no endpoint takes it yet, so the rail
  // keeps it while the page is open.
  const [efforts, setEfforts] = useState<Record<string, string | null>>({})
  // The agent whose menu is open: the fisheye holds that agent alone, so its menu has a face to
  // sit beside.
  const [openKey, setOpenKey] = useState<string | null>(null)
  const { surfaceRef, scrollerRef, contentRef, scale, maxLength } = useRailFit()
  const assistance = oneFaceForEachRole(agents.assistance)
  const shown = [...oneFaceForEachRole(agents.main), ...assistance]

  if (shown.length === 0) return null

  return (
    <FloatingSurface
      ref={surfaceRef}
      as="nav"
      aria-label={workAreaMessages.rail}
      material="glass"
      size="none"
      className="origin-top-left overflow-visible rounded-lg px-2.5 py-1.5 transition-transform duration-200 ease-out motion-reduce:transition-none"
      style={scale < 1 ? { transform: `scale(${String(scale)})` } : undefined}
    >
      {/* Nothing in the layout moves while the faces magnify, and nothing clips them at the sides:
          each face leans out over the edge of the rail, toward the chat, as it grows. A box that
          scrolls clips at its sides too, so once the rail scrolls, the box reaches out on both:
          toward the chat by the room a grown face takes, and toward the window over the padding
          of the rail, for the ring of a focus. The same margins back keep the width of the rail.
          It shows no bar of its own, which would stand out there, the room it adds passes the
          pointer on to what is behind it, and a face scrolled to by the keyboard keeps room for
          its ring above and below. */}
      <div
        ref={scrollerRef}
        data-scrolls={maxLength === null ? undefined : true}
        style={maxLength === null ? undefined : { maxHeight: maxLength }}
        className="data-scrolls:pointer-events-none data-scrolls:-mr-6 data-scrolls:-ml-2.5 data-scrolls:no-scrollbar data-scrolls:scroll-py-2 data-scrolls:overflow-x-hidden data-scrolls:overflow-y-auto data-scrolls:pr-6 data-scrolls:pl-2.5"
      >
        <AnimatedSize className="overflow-visible">
          <div ref={contentRef} className="pointer-events-auto">
            <Fisheye
              lift="right"
              heldKey={openKey ?? undefined}
              className="flex flex-col items-center gap-2 py-2.5"
            >
              {shown.map((agent) => (
                <Fragment key={agent.role}>
                  {/* The agents of the two workflows sit apart by a line: the ones that work on
                      the project above, the one that answers a message about the app under. */}
                  {agent === assistance[0] && (
                    <span aria-hidden className="my-2 h-px w-6 bg-foreground/15" />
                  )}
                  <div data-fisheye-item data-fisheye-key={agent.role}>
                    <AgentButton
                      agent={agent}
                      isActive={isAgentKnown && agent.role === current?.role}
                      isOpen={openKey === agent.role}
                      onOpenChange={(isOpen) => {
                        setOpenKey(isOpen ? agent.role : null)
                      }}
                      effort={efforts[agent.role] ?? null}
                      onChooseEffort={(effort) => {
                        setEfforts((before) => ({ ...before, [agent.role]: effort }))
                      }}
                    />
                  </div>
                </Fragment>
              ))}
            </Fisheye>
          </div>
        </AnimatedSize>
      </div>
    </FloatingSurface>
  )
}

interface AgentButtonProps {
  agent: WorkAgent
  /** The agent at work now, which the rail marks. */
  isActive?: boolean
  /** Whether the menu of the agent is open, which the rail holds. */
  isOpen: boolean
  onOpenChange: (isOpen: boolean) => void
  effort: string | null
  onChooseEffort: (effort: string | null) => void
}

/** How the face of an agent shows by its state: the agent at work now stands out from the rest. */
const faceForms = {
  idle: { variant: 'ghost' as const, color: 'neutral' as const },
  active: { variant: 'soft' as const, color: 'primary' as const },
}

/**
 * The face of one agent of the rail, with its menu. A mouse that rests on the face opens the menu,
 * which stays while the pointer is on it (`useHoverIntent`); a click or a tap opens it at once,
 * and so does the keyboard with the trigger itself.
 */
function AgentButton({
  agent,
  isActive = false,
  isOpen,
  onOpenChange,
  effort,
  onChooseEffort,
}: AgentButtonProps) {
  const form = faceForms[isActive ? 'active' : 'idle']
  const hover = useHoverIntent({
    onOpenChange,
    openMs: agentMenuOpenMs,
    closeMs: agentMenuCloseMs,
  })

  return (
    /* The menu is not modal, so the rail keeps taking the pointer while it is open. */
    <DropdownMenu modal={false} open={isOpen} onOpenChange={onOpenChange}>
      <DropdownMenuTrigger asChild>
        <Button
          type="button"
          variant={form.variant}
          color={form.color}
          size="icon-lg"
          className="size-10 hover:bg-transparent"
          aria-label={agent.label}
          aria-pressed={isActive}
          {...hover.trigger}
        >
          <AgentFace seed={agent.role} size="default" isStill />
        </Button>
      </DropdownMenuTrigger>
      <AgentMenu
        agent={agent}
        effort={effort}
        onChooseEffort={onChooseEffort}
        surface={hover.surface}
      />
    </DropdownMenu>
  )
}
