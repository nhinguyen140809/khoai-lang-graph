'use client'

import { type ReactNode, useContext } from 'react'

import type { TransientShow } from '@/shared/lib/transient'

import { CalloutContext } from '../CalloutProvider'

/** The callout this content is of, as it shows; none outside a callout. */
export function useCallout(): TransientShow<ReactNode> | null {
  return useContext(CalloutContext)
}
