import Link from 'next/link'

import { BackgroundArea, GlowBackground } from '@/shared/components/background'
import { Button } from '@/shared/components/ui/button'
import { routes } from '@/shared/routes'

export default function NotFound() {
  return (
    <BackgroundArea
      as="main"
      background={<GlowBackground arrangement="crest" />}
      className="flex min-h-svh flex-col items-center justify-center gap-8 p-6"
    >
      {/*
       * The number as glass: the crest arrangement of the background rises half a circle of light
       * through it, from the foot of the page.
       */}
      <p
        aria-hidden
        className="bg-linear-to-b from-(--glass-text-from) to-(--glass-text-to) bg-clip-text font-heading text-hero font-bold tracking-tight text-transparent select-none"
      >
        404
      </p>
      <div className="flex flex-col items-center gap-1.5 text-center">
        <h1 className="text-3xl font-semibold tracking-tight">Page not found</h1>
        <p className="max-w-sm text-sm text-balance text-muted-foreground">
          No page exists at this address. Check the link, or go back to the app.
        </p>
      </div>
      <Button asChild>
        <Link href={routes.home()}>Back to the app</Link>
      </Button>
    </BackgroundArea>
  )
}
