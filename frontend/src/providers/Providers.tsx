'use client'

import { ThemeProvider } from 'next-themes'
import type { ReactNode } from 'react'

import { Toaster } from '@/shared/components/ui/sonner'
import { TooltipProvider } from '@/shared/components/ui/tooltip'
import { useHostOfPage, viewOfHost } from '@/shared/routes'

import { MockingProvider } from './MockingProvider'
import { QueryProvider } from './QueryProvider'

interface ProvidersProps {
  children: ReactNode
}

// Where the toast drops in from, by the view of the page: from the top, in the middle, in the
// user view; from the corner of an editor, in the developer view.
const toastPositions = {
  user: 'top-center',
  developer: 'bottom-right',
} as const

/**
 * App-wide context providers, composed in order. Each provider with its own setup lives in its
 * own file in this folder; add new global providers here, not in app/layout.tsx.
 */
export function Providers({ children }: ProvidersProps) {
  // The host of the page names the view, which the toaster takes its place from: the server does
  // not know the host, so it draws the view with no label, which settles with the browser.
  const view = viewOfHost(useHostOfPage())

  return (
    // ThemeProvider stays outermost: its theme script must be part of the server-rendered HTML.
    <ThemeProvider attribute="class" defaultTheme="dark" enableSystem>
      <MockingProvider>
        <QueryProvider>
          <TooltipProvider>
            {children}
            <Toaster position={toastPositions[view]} />
          </TooltipProvider>
        </QueryProvider>
      </MockingProvider>
    </ThemeProvider>
  )
}
