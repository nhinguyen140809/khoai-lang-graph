import type { ReactNode } from 'react'

import { BackgroundArea, GlowBackground } from '@/shared/components/background'
import { Button } from '@/shared/components/ui/button'
import { cn } from '@/shared/lib/cn'

interface ScreenPlaceProps {
  /** The screen is the whole page: a `main` as tall as the window. Else it fills its place. */
  isPage?: boolean
}

interface ErrorScreenProps extends ScreenPlaceProps {
  /** The large word behind the title, such as "404". */
  mark: string
  title: string
  description: string
  action?: ReactNode
  /** Announces the screen at once to assistive technology. */
  isAlert?: boolean
}

/** The look of every screen that has no page to show: change it here for all of them. */
function ErrorScreen({
  mark,
  title,
  description,
  action,
  isAlert = false,
  isPage = false,
}: ErrorScreenProps) {
  return (
    <BackgroundArea
      as={isPage ? 'main' : 'div'}
      background={<GlowBackground arrangement="crest" />}
      className={cn(
        'flex flex-col items-center justify-center gap-8 p-6',
        isPage ? 'min-h-svh' : 'h-full min-h-96 flex-1 rounded-lg',
      )}
    >
      {/*
       * The mark as glass: the crest arrangement of the background rises half a circle of light
       * through it, from the foot of the screen.
       */}
      <p
        aria-hidden
        className="bg-linear-to-b from-(--glass-text-from) to-(--glass-text-to) bg-clip-text font-heading text-hero font-bold tracking-tight text-transparent select-none"
      >
        {mark}
      </p>
      <div role={isAlert ? 'alert' : undefined} className="flex flex-col items-center gap-8">
        <div className="flex flex-col items-center gap-1.5 text-center">
          <h1 className="text-3xl font-semibold tracking-tight">{title}</h1>
          <p className="max-w-sm text-sm text-balance text-muted-foreground">{description}</p>
        </div>
        {action}
      </div>
    </BackgroundArea>
  )
}

interface NotFoundScreenProps extends ScreenPlaceProps {
  /** What does not exist, e.g. "Project not found". */
  title: string
  /** What happened and what to do. */
  description: string
  /** The way back, usually a link. */
  action?: ReactNode
}

/**
 * A page of its own for what does not exist: a whole address, or a whole project. What is missing
 * inside a frame that stays in use, such as in a tab, shows a `NotFoundState`.
 */
export function NotFoundScreen(props: NotFoundScreenProps) {
  return <ErrorScreen mark="404" {...props} />
}

interface FailedScreenProps {
  /** What failed, in words a user understands. */
  message: string
  /** Pass the query's `refetch` or the error boundary's `retry`. */
  onRetry: () => void
}

/**
 * A whole page for what failed to show, outside every frame. A failure inside a frame, such as in a
 * tab, shows an `ErrorState`.
 */
export function FailedScreen({ message, onRetry }: FailedScreenProps) {
  return (
    <ErrorScreen
      mark="Error"
      title="Something went wrong"
      description={message}
      action={<Button onClick={onRetry}>Try again</Button>}
      isAlert
      isPage
    />
  )
}
