'use client'

import { cn } from 'cn'
import type { ComponentProps, CSSProperties, ReactNode } from 'react'

import { usePresence } from '../presence/hooks/usePresence'
import { dockZoomMs } from './dock-zoom.constants'
import { useDockZoom } from './hooks/useDockZoom'

interface DockZoomProps extends Omit<ComponentProps<'div'>, 'style'> {
  /** Whether the content is open. */
  present: boolean
  /** The id of the element the content grows out of and goes back into, such as the button that opens it. */
  originId: string
  /** How long the way in and the way back take, in milliseconds. */
  duration?: number
  children: ReactNode
}

/**
 * Content that comes and goes by growing out of another element and going back into it, the way a
 * window of macOS opens out of its icon in the dock and minimizes back into it: the content scales
 * and slides between its own place and the place of that element. The element is looked up by
 * `originId` whenever the content turns, so the move follows wherever it has gone; while it is
 * not there, and before it is found, the content comes and goes with no motion. It leaves the page
 * only after the way back has played, and nothing moves when the user asked for less motion.
 */
function DockZoom({
  present,
  originId,
  duration = dockZoomMs,
  className,
  children,
  ...props
}: DockZoomProps) {
  const isMounted = usePresence(present, duration)
  const { ref, from } = useDockZoom(present, originId)
  if (!isMounted) return null

  return (
    <div
      ref={ref}
      data-slot="dock-zoom"
      data-state={present ? 'open' : 'closed'}
      style={
        // The custom properties of the motion, which the keyframes read; CSSProperties does not
        // know them, for they are not of any one component.
        from === null
          ? undefined
          : ({
              '--dock-zoom-x': from.x,
              '--dock-zoom-y': from.y,
              '--dock-zoom-scale': from.scale,
              '--dock-zoom-ms': `${String(duration)}ms`,
            } as CSSProperties)
      }
      className={cn(
        'motion-reduce:animate-none',
        from !== null && (present ? 'animate-dock-zoom-in' : 'animate-dock-zoom-out'),
        className,
      )}
      {...props}
    >
      {children}
    </div>
  )
}

export { DockZoom }
