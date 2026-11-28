'use client'

import { AgentFace } from '@/shared/components/face'
import {
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSeparator,
  DropdownMenuSub,
  DropdownMenuSubContent,
  DropdownMenuSubTrigger,
} from '@/shared/components/ui/dropdown-menu'

import { useAgentModelChoice } from '../hooks/useAgentModelChoice'
import { workAreaMessages, workEffortLabels, workEfforts } from '../work-area.constants'
import type { AgentModelChoice, WorkAgent } from '../work-area.types'
import { modelSummaryOf } from '../work-area.utils'

/** The value of the choice of no model and of no effort: the one the server makes on its own. */
const ownChoice = 'own'

/** A choice applies at once and the menu stays open, for the other field may be set in the same visit. */
const keepMenuOpen = (event: Event) => {
  event.preventDefault()
}

interface AgentMenuProps {
  /** The agent of the rail the menu is about. */
  agent: WorkAgent
  /** How hard the agent thinks, which the user chose for it and the rail keeps, for no endpoint takes it yet. */
  effort: string | null
  /** Takes the effort the user chose for the agent. */
  onChooseEffort: (effort: string | null) => void
  /** What the menu and the values it opens beside it take, so that the pointer on either holds the menu open. */
  surface: Pick<
    React.ComponentProps<typeof DropdownMenuContent>,
    'onPointerEnter' | 'onPointerLeave'
  >
}

/**
 * The menu of one agent of the rail, laid out as the filters of the side list of the library view
 * are: the agent with the stage it works in, and under it an entry for each thing the user
 * chooses, which opens the values beside it when the pointer rests on it. The model, which the
 * settings of the user name for the role, is one of the catalog that serves it, or the model of
 * the server; the effort is for now a sketch, for no endpoint takes it. A choice applies at once
 * and the menu stays open, as the filters of the side list do, until the pointer leaves it.
 */
export function AgentMenu({ agent, effort, onChooseEffort, surface }: AgentMenuProps) {
  const model = useAgentModelChoice(agent.role)
  const effortLevel = workEfforts.find((level) => level === effort)

  return (
    <DropdownMenuContent
      side="right"
      align="center"
      sideOffset={8}
      collisionPadding={16}
      aria-label={agent.label}
      className="w-56"
      {...surface}
    >
      <DropdownMenuLabel className="flex-row items-center gap-2 px-2 py-1.5">
        <AgentFace seed={agent.role} size="sm" isStill />
        <span className="flex min-w-0 flex-col">
          <span className="truncate text-sm font-semibold text-foreground">{agent.label}</span>
          <span className="truncate">{agent.stageTitle}</span>
        </span>
      </DropdownMenuLabel>
      <DropdownMenuSeparator />
      <DropdownMenuSub>
        <DropdownMenuSubTrigger>
          <span className="flex-1 text-left">{workAreaMessages.model}</span>
          <span className="max-w-28 truncate text-xs text-muted-foreground">
            {modelSummaryOf(model)}
          </span>
        </DropdownMenuSubTrigger>
        <DropdownMenuSubContent className="w-52" {...surface}>
          <ModelValues model={model} />
        </DropdownMenuSubContent>
      </DropdownMenuSub>
      <DropdownMenuSub>
        <DropdownMenuSubTrigger>
          <span className="flex-1 text-left">{workAreaMessages.effort}</span>
          <span className="text-xs text-muted-foreground">
            {effortLevel === undefined
              ? workAreaMessages.effortDefault
              : workEffortLabels[effortLevel]}
          </span>
        </DropdownMenuSubTrigger>
        <DropdownMenuSubContent className="w-52" {...surface}>
          <DropdownMenuRadioGroup
            value={effort ?? ownChoice}
            onValueChange={(next) => {
              onChooseEffort(next === ownChoice ? null : next)
            }}
          >
            <DropdownMenuRadioItem value={ownChoice} onSelect={keepMenuOpen}>
              {workAreaMessages.effortDefault}
            </DropdownMenuRadioItem>
            {workEfforts.map((level) => (
              <DropdownMenuRadioItem key={level} value={level} onSelect={keepMenuOpen}>
                {workEffortLabels[level]}
              </DropdownMenuRadioItem>
            ))}
          </DropdownMenuRadioGroup>
        </DropdownMenuSubContent>
      </DropdownMenuSub>
    </DropdownMenuContent>
  )
}

/** The values of the model field: the models of the role once they are there, else how they stand. */
function ModelValues({ model }: { model: AgentModelChoice }) {
  if (model.state === 'pending') {
    return <DropdownMenuItem disabled>{workAreaMessages.modelsLoading}</DropdownMenuItem>
  }
  if (model.state === 'error') {
    return (
      <>
        <DropdownMenuLabel>{workAreaMessages.modelsError}</DropdownMenuLabel>
        <DropdownMenuItem
          onSelect={(event) => {
            keepMenuOpen(event)
            model.retry()
          }}
        >
          {workAreaMessages.retry}
        </DropdownMenuItem>
      </>
    )
  }

  return (
    <DropdownMenuRadioGroup
      value={model.chosenId ?? ownChoice}
      onValueChange={(modelId) => {
        model.choose(modelId === ownChoice ? null : modelId)
      }}
    >
      <DropdownMenuRadioItem value={ownChoice} onSelect={keepMenuOpen}>
        {workAreaMessages.serverDefault}
      </DropdownMenuRadioItem>
      {model.options.map((entry) => (
        <DropdownMenuRadioItem key={entry.model_id} value={entry.model_id} onSelect={keepMenuOpen}>
          <span className="truncate">{entry.display_name}</span>
        </DropdownMenuRadioItem>
      ))}
    </DropdownMenuRadioGroup>
  )
}
