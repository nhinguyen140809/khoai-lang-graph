import { cn } from 'cn'
import type { ComponentProps, ReactNode } from 'react'

interface BackgroundAreaProps extends ComponentProps<'div'> {
  /** The element: a landmark, such as `main`, when the area is the page. */
  as?: 'div' | 'main' | 'section'
  /** The background behind the content, such as a `GlowBackground`. */
  background: ReactNode
}

/**
 * An area with a background behind its content, and everything that a background needs of the area
 * that holds it: it stacks the background behind what it shows, clips what goes past its edge, and
 * has a fill of its own for the background to blend with. Give its layout with the class.
 */
export function BackgroundArea({
  as: Element = 'div',
  background,
  className,
  children,
  ...props
}: BackgroundAreaProps) {
  return (
    <Element className={cn('relative isolate overflow-hidden bg-background', className)} {...props}>
      {background}
      {children}
    </Element>
  )
}
