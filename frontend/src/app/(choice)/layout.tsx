import type { ReactNode } from 'react'

import { BackgroundArea, GlowBackground } from '@/shared/components/background'

interface ChoiceLayoutProps {
  children: ReactNode
}

/** The page that asks which view to use: a blank page with its content in the middle. */
export default function ChoiceLayout({ children }: ChoiceLayoutProps) {
  return (
    <BackgroundArea
      as="main"
      background={<GlowBackground arrangement="corners" />}
      className="flex min-h-svh items-center justify-center px-6 py-12 text-foreground"
    >
      {children}
    </BackgroundArea>
  )
}
