'use client'

import { type ComponentProps, useState } from 'react'

import { useModels, useModelSettings } from '@/modules/llm-model/entities'
import { useChooseModel } from '@/modules/llm-model/features/choose-model'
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
import type { WorkAgent } from '../work-area.types'

interface AgentCardProps {
  /** The agent of the rail the card is about. */
  agent: WorkAgent
  /** How hard the agent thinks, which the user chose for it and the rail keeps, for no endpoint takes it yet. */
  effort: string | null
  /** Takes the effort the user chose for the agent. */
  onChooseEffort: (effort: string | null) => void
  /** Closes the card, which is what Apply does besides taking the choices. */
  onClose: () => void
  /** The pointer on the card holds it open, and leaving it lets it close; the well of the card passes both. */
  onPointerEnter?: ComponentProps<typeof PopoverContent>['onPointerEnter']
  onPointerLeave?: ComponentProps<typeof PopoverContent>['onPointerLeave']
}

/**
 * The card of one agent of the rail, laid out as the filters of a list are: the agent with the
 * stage it works in, and under it a row of chips for each thing the user chooses. The model, which
 * the settings of the user name for the role, is one of the catalog that serves it, or the model of
 * the server; choosing it saves with Apply. The effort is for now a sketch, for no endpoint takes
 * it, and the server may not take it for every model.
 */
export function AgentCard({
  agent,
  effort,
  onChooseEffort,
  onClose,
  onPointerEnter,
  onPointerLeave,
}: AgentCardProps) {
  const settings = useModelSettings()
  const models = useModels()
  const chooseModel = useChooseModel()
  const currentModel =
    settings.data?.find((setting) => setting.agent_role === agent.role)?.model_id ?? null
  const allowed = (models.data ?? []).filter((entry) => entry.allowed_roles.includes(agent.role))
  // What the user points at, before Apply takes it; untouched, it follows the setting as it loads.
  // The effort follows the sketch the rail keeps until the user changes it here.
  const [draftModel, setDraftModel] = useState<string | null | undefined>(undefined)
  const [draftEffort, setDraftEffort] = useState<string | undefined>(undefined)
  const model = draftModel ?? currentModel
  const nextEffort = draftEffort ?? effort
  const hasNothingToClear = model === currentModel && nextEffort === effort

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
          // The model saves only when it changed; the effort stays with the rail either way, and
          // the card closes when the save has landed, so a failure leaves it open to try again.
          onChooseEffort(nextEffort)
          if (model === currentModel) {
            onClose()
            return
          }
          chooseModel.mutate({ role: agent.role, modelId: model }, { onSuccess: onClose })
        }}
      >
        <div className="flex flex-col gap-4 p-4">
          <fieldset>
            <legend className="mb-2 text-sm font-semibold">{workAreaMessages.model}</legend>
            <div className="flex flex-wrap gap-2">
              <FilterChip
                pressed={model === null}
                onClick={() => {
                  setDraftModel(null)
                }}
              >
                {workAreaMessages.serverDefault}
              </FilterChip>
              {allowed.map((entry) => (
                <FilterChip
                  key={entry.model_id}
                  pressed={model === entry.model_id}
                  onClick={() => {
                    setDraftModel(entry.model_id)
                  }}
                >
                  {entry.display_name}
                </FilterChip>
              ))}
            </div>
          </fieldset>
          <fieldset>
            <legend className="mb-2 text-sm font-semibold">{workAreaMessages.effort}</legend>
            <div className="flex flex-wrap gap-2">
              {workEfforts.map((level) => (
                <FilterChip
                  key={level}
                  pressed={nextEffort === level}
                  onClick={() => {
                    setDraftEffort(level)
                  }}
                >
                  {workEffortLabels[level]}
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
              setDraftModel(undefined)
              setDraftEffort(undefined)
            }}
          >
            {workAreaMessages.clear}
          </Button>
          <Button type="submit" disabled={chooseModel.isPending}>
            {workAreaMessages.apply}
          </Button>
        </div>
      </form>
    </PopoverContent>
  )
}
