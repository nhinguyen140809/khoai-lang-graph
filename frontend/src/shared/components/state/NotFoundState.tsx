import type { ReactNode } from 'react'

import { CenteredState } from './CenteredState'
import { EmptyState } from './EmptyState'
import type { StateSize } from './state.types'

interface NotFoundStateProps {
  /** What does not exist, e.g. "Thread not found". */
  title?: string
  /** What happened and what to do. Shown in the `page` size only. */
  description?: string
  /** The way back, usually a link. */
  action?: ReactNode
  size?: StateSize
  className?: string
}

/**
 * Shown when an item, or what a frame that stays in use was asked to show, does not exist; an
 * address of its own shows a `NotFoundScreen`.
 */
export function NotFoundState({
  title = 'Page not found',
  description = 'No page exists at this address. Check the link and try again.',
  action,
  size = 'page',
  className,
}: NotFoundStateProps) {
  if (size === 'compact') {
    return (
      <EmptyState
        size="compact"
        title={title}
        action={action}
        {...(className !== undefined && { className })}
      />
    )
  }

  return (
    <CenteredState className={className}>
      <div className="flex w-full flex-col items-center gap-5 text-center">
        <div className="flex flex-col items-center gap-1.5">
          <h2 className="text-lg font-semibold">{title}</h2>
          <p className="max-w-sm text-sm text-balance text-muted-foreground">{description}</p>
        </div>
        {action}
      </div>
    </CenteredState>
  )
}
