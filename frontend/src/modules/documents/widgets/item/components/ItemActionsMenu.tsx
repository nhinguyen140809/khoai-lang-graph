'use client'

import { MoreHorizontalIcon } from 'lucide-react'

import { type ArtifactItem } from '@/modules/artifact/entities'
import { useProjectId } from '@/modules/project/entities'
import { useViewTraceAction } from '@/modules/trace/features/view-trace'
import { Button } from '@/shared/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuTrigger,
} from '@/shared/components/ui/dropdown-menu'
import { DropdownActionItem } from '@/shared/components/ui/menu-action'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/shared/components/ui/tooltip'

import { itemActionsMessages } from '../item-page.constants'

/**
 * The menu of the actions of an item, on one icon button beside its title: View its trace, with
 * its icon and the reason it cannot run now.
 */
export function ItemActionsMenu({ record }: { record: ArtifactItem }) {
  const viewTrace = useViewTraceAction(useProjectId())({ id: record.id })

  return (
    <DropdownMenu>
      <Tooltip>
        <TooltipTrigger asChild>
          <DropdownMenuTrigger asChild>
            <Button variant="ghost" size="icon-sm" className="text-muted-foreground">
              <MoreHorizontalIcon aria-hidden />
              <span className="sr-only">{itemActionsMessages.more}</span>
            </Button>
          </DropdownMenuTrigger>
        </TooltipTrigger>
        <TooltipContent>{itemActionsMessages.more}</TooltipContent>
      </Tooltip>
      <DropdownMenuContent align="end" className="w-48">
        <DropdownActionItem
          icon={viewTrace.icon}
          label={viewTrace.label}
          disabledReason={viewTrace.disabledReason}
          onSelect={viewTrace.run}
        />
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
