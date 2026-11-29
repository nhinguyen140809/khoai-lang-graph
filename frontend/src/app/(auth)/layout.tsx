import type { ReactNode } from 'react'

import { BackgroundArea, GlowBackground } from '@/shared/components/background'

interface AuthLayoutProps {
  children: ReactNode
}

/**
 * The pages that need no session: logging in and registering. Their column starts at one share
 * of the height of the screen from the top (`--auth-top-offset`), the same on both pages, so that
 * it does not move from one to the other, and a message of an error pushes only what is under it.
 */
export default function AuthLayout({ children }: AuthLayoutProps) {
  return (
    <BackgroundArea
      as="main"
      background={<GlowBackground arrangement="mirror" />}
      className="flex min-h-svh items-start justify-center px-6 pt-(--auth-top-offset) pb-12 text-foreground"
    >
      {children}
    </BackgroundArea>
  )
}
