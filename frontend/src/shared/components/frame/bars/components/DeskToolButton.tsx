'use client'

import { cn } from 'cn'
import { cloneElement, isValidElement, type ReactNode } from 'react'

import { Button } from '@/shared/components/ui/button'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/shared/components/ui/tooltip'

import type { DeskTool } from '../desk-tool.types'

interface DeskToolButtonProps {
  tool: Pick<DeskTool, 'label' | 'icon' | 'isActive' | 'onSelect'>
}

/** The icon of a tool in the rail, a size larger than the default of a button. */
function largeIcon(icon: ReactNode): ReactNode {
  return isValidElement<{ className?: string }>(icon)
    ? cloneElement(icon, { className: cn('size-5', icon.props.className) })
    : icon
}

/**
 * The button of a tool: its icon, with the name in a tooltip. It shows as pressed while the tool is
 * open: its fill and its icon take the primary color, so that it stands out from a button that is
 * only pointed at.
 * @view user
 */
export function DeskToolButton({ tool }: DeskToolButtonProps) {
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <Button
          variant={tool.isActive ? 'soft' : 'ghost'}
          color={tool.isActive ? 'primary' : 'neutral'}
          // Quiet at rest, full and on the solid hover fill of the design system when pointed at,
          // and in the color of the app while the panel of the tool is open.
          className="text-muted-foreground not-aria-pressed:hover:bg-accent not-aria-pressed:hover:text-accent-foreground aria-pressed:text-primary"
          size="icon-lg"
          aria-pressed={tool.isActive}
          onClick={tool.onSelect}
        >
          {largeIcon(tool.icon)}
          <span className="sr-only">{tool.label}</span>
        </Button>
      </TooltipTrigger>
      <TooltipContent side="left">{tool.label}</TooltipContent>
    </Tooltip>
  )
}
