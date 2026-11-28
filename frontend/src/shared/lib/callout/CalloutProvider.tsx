'use client'

import { createContext, type ReactNode } from 'react'

import type { TransientShow } from '@/shared/lib/transient'

export const CalloutContext = createContext<TransientShow<ReactNode> | null>(null)

/**
 * Wraps the content of a callout with the callout itself, as it shows: what is showing, what
 * holds it while it is read, and how it leaves at once. The content decides what it takes of it,
 * so a place can show content that says nothing of it.
 */
export function CalloutProvider({
  value,
  children,
}: {
  value: TransientShow<ReactNode>
  children: ReactNode
}) {
  return <CalloutContext.Provider value={value}>{children}</CalloutContext.Provider>
}
