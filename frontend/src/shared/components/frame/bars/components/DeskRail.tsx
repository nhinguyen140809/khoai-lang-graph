'use client'

import { Fisheye } from '@/shared/components/animation'

import { useRegisteredDeskRailInset } from '../hooks/useRegisteredDeskRailInset'
import { useRegisteredDeskTools } from '../hooks/useRegisteredDeskTools'
import { DeskToolButton } from './DeskToolButton'

/**
 * The rail at the right edge of the desk: the tools of the open project, each an icon with its name
 * in a tooltip. It sits as far from the edge as the page asks (`useDeskRailInset`), and flush with
 * it while the page asks for nothing. A page that offers no tool has no rail.
 * @view user
 */
export function DeskRail() {
  const tools = useRegisteredDeskTools()
  const inset = useRegisteredDeskRailInset() ?? 'none'
  if (tools.length === 0) return null

  return (
    <nav
      aria-label="Project tools"
      data-inset={inset}
      className="flex shrink-0 flex-col rounded-lg border border-foreground/10 surface-glass px-2 py-2 transition-all duration-200 ease-out data-[inset=sm]:mr-2 motion-reduce:transition-none"
    >
      {/* The tools magnify under the pointer as the icons of the dock of macOS do: each item keeps
          its place and the rail its size, and a tool leans out over the edge, toward the page, as
          it grows. */}
      <Fisheye lift="left" className="flex flex-col items-center gap-1.5">
        {tools.map(({ key, ...tool }) => (
          <div key={key} data-fisheye-item>
            <DeskToolButton tool={tool} appearance="icon" />
          </div>
        ))}
      </Fisheye>
    </nav>
  )
}
