'use client'

import type { Route } from 'next'
import type { ReactNode } from 'react'

import { BrandLink } from '@/shared/components/brand'
import { ScrollArea } from '@/shared/components/ui/scroll-area'

import { DeskBar } from '../../bars/components/DeskBar'
import { DeskRail } from '../../bars/components/DeskRail'
import { SearchButton } from '../../bars/components/SearchButton'
import { CommandPalette } from '../../palette/components/CommandPalette'

interface DeskProps {
  /** The address of the home page, which the name of the app leads to. */
  homeHref: Route
  /** The menu of the account, at the end of the bar. */
  accountMenu: ReactNode
  /** Components that render nothing in place: dialogs mounted once. */
  contributions?: ReactNode
  /** The page on show. */
  children: ReactNode
}

/**
 * The desk, the frame of the user view: the bar at the top, with the name of the app and the items
 * that the pages place at its left (`useDeskBarItem`, `DeskBarItem`), the search in the middle, and
 * the items at its right with the account at the end; under it the page, which has the whole width,
 * and at the right edge the rail of the tools of the open project (`DeskRail`, `useDeskTool`),
 * whose tools open beside the page. The projects are on the start page. The desk names no object of
 * the product: the account menu, the items of the bar and the dialogs come from the modules.
 * @view user
 */
export function Desk({ homeHref, accountMenu, contributions, children }: DeskProps) {
  return (
    <div className="flex h-svh flex-col gap-1 overflow-hidden p-1">
      <div className="flex shrink-0 items-center gap-2">
        <DeskBar
          leading={<BrandLink href={homeHref} className="shrink-0 text-sm" />}
          divider={
            <span aria-hidden className="-mx-1 shrink-0 text-muted-foreground/60 select-none">
              /
            </span>
          }
          center={<SearchButton size="sm" />}
          trailing={accountMenu}
        />
      </div>
      <div className="flex min-h-0 flex-1 gap-1">
        {/* Every page scrolls here, so no page makes a scroll area of its own: a page taller than
            this scrolls it, and a page that fills its height keeps the scrolling of its own parts. */}
        <main className="min-h-0 min-w-0 flex-1">
          <ScrollArea fillContent className="h-full">
            <div className="flex h-full flex-col">{children}</div>
          </ScrollArea>
        </main>
        <DeskRail />
      </div>
      <CommandPalette />
      {contributions}
    </div>
  )
}
