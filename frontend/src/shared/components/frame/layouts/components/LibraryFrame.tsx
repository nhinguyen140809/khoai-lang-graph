'use client'

import type { CSSProperties } from 'react'

import { BrandLink, LogoMark } from '@/shared/components/brand'
import { ScrollArea } from '@/shared/components/ui/scroll-area'
import {
  Sidebar,
  SidebarHeader,
  SidebarInset,
  SidebarProvider,
} from '@/shared/components/ui/sidebar'

import { DeskBar } from '../../bars/components/DeskBar'
import { DeskToolsInBar } from '../../bars/components/DeskToolsInBar'
import { useRegisteredDeskRailInset } from '../../bars/hooks/useRegisteredDeskRailInset'
import { CommandPalette } from '../../palette/components/CommandPalette'
import { SidebarEdge } from '../../sidebar/components/SidebarEdge'
import { SidebarToggle } from '../../sidebar/components/SidebarToggle'
import { useResizableSidebar } from '../../sidebar/hooks/useResizableSidebar'
import type { DeskFrameProps } from '../desk-frame.types'

/**
 * The library arrangement of the desk, the frame of the user view: a side list at the left and the page beside it, which
 * fills the rest of the window, under the bar at the top of the desk (`DeskBar`), where the pages
 * place their items with `useDeskBarItem` or `DeskBarItem`; a page that places none has no bar. The first row of the side list holds
 * the button that folds it and the name of the app. The edge of the side list resizes it when
 * dragged, and folds it to a rail of icons once dragged well past its narrowest width
 * (`useResizableSidebar`); folded, the button keeps its place at the top left. On a phone the side
 * list is never a rail: it opens over the page from a button at the top left of the page. The desk names no object of the product: what
 * the side list holds, the items of the bar and the dialogs come from the modules.
 * @view user
 */
export function LibraryFrame({ sidebar, homeHref, contributions, children }: DeskFrameProps) {
  const { isOpen, setOpen, width, isResizing, edgeProps } = useResizableSidebar()

  return (
    <SidebarProvider
      open={isOpen}
      onOpenChange={setOpen}
      // While the edge is dragged, the side list follows the pointer without its motion.
      data-resizing={isResizing ? '' : undefined}
      style={{ '--sidebar-width': `${String(width)}px` } as CSSProperties}
      className="h-svh gap-1 overflow-hidden p-1 data-resizing:select-none data-resizing:**:transition-none"
    >
      <Sidebar collapsible="icon">
        <SidebarHeader className="flex-row items-center gap-1">
          {/* Folded to its rail, the button shows the mark of the app, and the icon when pointed at. */}
          <SidebarToggle restingMark={<LogoMark className="size-5" />} />
          <BrandLink
            href={homeHref}
            display="name"
            className="text-lg font-semibold tracking-tight group-data-[collapsible=icon]:hidden"
          />
        </SidebarHeader>
        {sidebar}
        <SidebarEdge {...edgeProps} />
      </Sidebar>
      <SidebarInset className="min-h-0 min-w-0">
        <DeskTop />
        {/* Every page scrolls here, so no page makes a scroll area of its own: a page taller than
            this scrolls it, and a page that fills its height keeps the scrolling of its own parts. */}
        <ScrollArea fillContent className="min-h-0 flex-1">
          <div className="flex h-full flex-col">{children}</div>
        </ScrollArea>
      </SidebarInset>
      <DeskToolsInBar />
      <CommandPalette />
      {contributions}
    </SidebarProvider>
  )
}

/**
 * The top of the page. On a phone, where the side list opens over the page, it starts with the
 * button that opens it, at the top left, and the bar follows when the page has one; on a wider
 * screen it holds the bar alone, and takes no height without one. It sits a little in from the
 * sides, and flush with them while the page asks for it (`useDeskRailInset`), so that the bar
 * lines up with what floats under it.
 */
function DeskTop() {
  const inset = useRegisteredDeskRailInset()

  return (
    <div
      data-inset={inset}
      className="flex shrink-0 items-center gap-2 px-2 transition-all duration-200 ease-out data-[inset=none]:px-0 motion-reduce:transition-none max-md:h-12"
    >
      <SidebarToggle className="md:hidden" />
      <DeskBar />
    </div>
  )
}
