'use client'

import { cn } from 'cn'
import type { ReactNode } from 'react'
import { ErrorBoundary } from 'react-error-boundary'

import { Stack } from '@/shared/components/ui/stack'

import { DeskBarSide } from '../desk-bar.types'
import { useRegisteredDeskBarItems } from '../hooks/useRegisteredDeskBarItems'

interface DeskBarProps {
  /** What stands before the items of the left side, such as the name of the app. */
  leading?: ReactNode
  /** What stands between `leading` and the items of the left side, shown only when that side has items, such as a slash. */
  divider?: ReactNode
  /** What stands in the middle of the bar, such as the search; the two sides then share the rest of the width. */
  center?: ReactNode
  /** What stands after the items of the right side, such as the account. */
  trailing?: ReactNode
}

/**
 * The bar at the top of the desk: the items that the pages register with `useDeskBarItem`, in two
 * stacks, the left side, which takes the free width and cuts what does not fit, and the right side.
 * A page that registers nothing has no bar, unless the arrangement of the desk brings `leading`,
 * `center` or `trailing` of its own. An item that fails to render leaves the bar, not the
 * page, and comes back when it registers a new content.
 */
export function DeskBar({ leading, divider, center, trailing }: DeskBarProps) {
  const items = useRegisteredDeskBarItems()
  const hasParts = leading !== undefined || center !== undefined || trailing !== undefined
  if (!hasParts && items[DeskBarSide.Left].length === 0 && items[DeskBarSide.Right].length === 0) {
    return null
  }

  // What stands before the items of the left side sits on their island, together with them.
  const hasLeft = leading !== undefined || items[DeskBarSide.Left].length > 0
  const hasRight = items[DeskBarSide.Right].length > 0 || trailing !== undefined

  return (
    <header className="flex h-10 min-w-0 flex-1 items-center gap-1">
      {hasLeft && (
        <BarIsland slot="left" className="min-w-0">
          {leading}
          {items[DeskBarSide.Left].length > 0 && divider}
          {items[DeskBarSide.Left].length > 0 && (
            <Stack direction="row" gap="2" className="min-w-0 overflow-hidden">
              <BarItems items={items[DeskBarSide.Left]} />
            </Stack>
          )}
        </BarIsland>
      )}
      {/* The free width keeps the left apart; the search sits beside the right, at its end. */}
      <div aria-hidden className="min-w-0 flex-1" />
      {center !== undefined && <BarIsland slot="center">{center}</BarIsland>}
      {hasRight && (
        <BarIsland slot="right" className="shrink-0">
          <Stack direction="row" gap="2" className="min-w-0 overflow-hidden">
            <BarItems items={items[DeskBarSide.Right]} />
          </Stack>
          {trailing}
        </BarIsland>
      )}
    </header>
  )
}

/**
 * One part of the bar on its own island of frost: what registers together stays together, and a
 * part that arrives late takes its place without moving the others.
 */
function BarIsland({
  slot,
  className,
  children,
}: {
  slot: 'left' | 'center' | 'right'
  className?: string
  children: ReactNode
}) {
  return (
    <div
      data-slot={`bar-${slot}`}
      className={cn(
        'flex h-full min-w-0 items-center gap-2 rounded-lg border border-foreground/10 surface-glass px-1.5',
        className,
      )}
    >
      {children}
    </div>
  )
}

/** The items of one side, each alone in a boundary, so that one that fails does not take the rest. */
function BarItems({ items }: { items: ReturnType<typeof useRegisteredDeskBarItems>[DeskBarSide] }) {
  return items.map(({ key, content }) => (
    <ErrorBoundary key={key} fallback={null} resetKeys={[content]}>
      {content}
    </ErrorBoundary>
  ))
}
