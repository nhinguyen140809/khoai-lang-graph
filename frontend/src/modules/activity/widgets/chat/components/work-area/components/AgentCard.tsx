'use client'

import { type ComponentProps, useState } from 'react'

import { useModels } from '@/modules/llm-model/entities'
import { AgentFace } from '@/shared/components/face'
import { FilterChip } from '@/shared/components/filter'
import { Button } from '@/shared/components/ui/button'
import {
  PopoverContent,
  PopoverDescription,
  PopoverHeader,
  PopoverTitle,
} from '@/shared/components/ui/popover'

import { workAreaMessages, workEffortLabels, workEfforts } from '../work-area.constants'
import type { WorkAgent, WorkAgentChoice } from '../work-area.types'

interface AgentCardProps {
  /** The agent of the rail the card is about. */
  agent: WorkAgent
  /** What the user has chosen for the agent, which the card starts from. */
  choice: WorkAgentChoice
  /** Takes what the user chose for the agent; nothing stores it yet, so the rail keeps it. */
  onApply: (choice: WorkAgentChoice) => void
  /** Closes the card, which is what Apply does besides taking the choice. */
  onClose: () => void
  /** The pointer on the card holds it open, and leaving it lets it close; the well of the card passes both. */
  onPointerEnter?: ComponentProps<typeof PopoverContent>['onPointerEnter']
  onPointerLeave?: ComponentProps<typeof PopoverContent>['onPointerLeave']
}

/**
 * The card of one agent of the rail, laid out as the filters of a list are: the agent with the
 * stage it works in, and under it a row of chips for each thing the user chooses, the model it
 * runs on and how hard it thinks. The model is one of the catalog that serves the role; the effort
 * is for now a sketch, for no endpoint takes it yet, and the server may not take it for every
 * model. What is chosen applies with Apply and comes back when the card opens again.
 */
export function AgentCard({
  agent,
  choice,
  onApply,
  onClose,
  onPointerEnter,
  onPointerLeave,
}: AgentCardProps) {
  const models = useModels()
  const allowed = (models.data ?? []).filter((model) => model.allowed_roles.includes(agent.role))
  const [draft, setDraft] = useState<WorkAgentChoice>(choice)
  const hasNothingToClear = draft.model === null && draft.effort === null

  return (
    <PopoverContent
      side="right"
      align="start"
      aria-label={agent.label}
      className="w-80 max-w-popover gap-0 p-0"
      onPointerEnter={onPointerEnter}
      onPointerLeave={onPointerLeave}
    >
      <PopoverHeader className="flex-row items-center gap-2.5 px-4 pt-4 pb-3">
        <AgentFace seed={agent.role} size="sm" />
        <div className="flex min-w-0 flex-col">
          <PopoverTitle className="truncate">{agent.label}</PopoverTitle>
          <PopoverDescription>{workAreaMessages.worksIn(agent.stageTitle)}</PopoverDescription>
        </div>
      </PopoverHeader>
      <form
        onSubmit={(event) => {
          event.preventDefault()
          onApply(draft)
          onClose()
        }}
      >
        <div className="flex flex-col gap-4 p-4">
          <fieldset>
            <legend className="mb-2 text-sm font-semibold">{workAreaMessages.model}</legend>
            <div className="flex flex-wrap gap-2">
              <FilterChip
                pressed={draft.model === null}
                onClick={() => {
                  setDraft((before) => ({ ...before, model: null }))
                }}
              >
                {workAreaMessages.serverDefault}
              </FilterChip>
              {allowed.map((model) => (
                <FilterChip
                  key={model.model_id}
                  pressed={draft.model === model.model_id}
                  onClick={() => {
                    setDraft((before) => ({ ...before, model: model.model_id }))
                  }}
                >
                  {model.display_name}
                </FilterChip>
              ))}
            </div>
          </fieldset>
          <fieldset>
            <legend className="mb-2 text-sm font-semibold">{workAreaMessages.effort}</legend>
            <div className="flex flex-wrap gap-2">
              {workEfforts.map((effort) => (
                <FilterChip
                  key={effort}
                  pressed={draft.effort === effort}
                  onClick={() => {
                    setDraft((before) => ({ ...before, effort }))
                  }}
                >
                  {workEffortLabels[effort]}
                </FilterChip>
              ))}
            </div>
          </fieldset>
        </div>
        <div className="flex items-center justify-between border-t px-4 py-3">
          {/* A link in the color of the text, so that Apply stays the one action of the form. */}
          <Button
            type="button"
            variant="link"
            className="h-auto px-0 text-muted-foreground hover:text-foreground"
            disabled={hasNothingToClear}
            onClick={() => {
              setDraft({ model: null, effort: null })
            }}
          >
            {workAreaMessages.clear}
          </Button>
          <Button type="submit">{workAreaMessages.apply}</Button>
        </div>
      </form>
    </PopoverContent>
  )
}
