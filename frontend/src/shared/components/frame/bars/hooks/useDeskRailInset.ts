'use client'

import { useMemo } from 'react'

import { useRegisterItem } from '@/shared/lib/registry'

import { useDeskRailInsetStore } from '../desk-rail-inset.store'
import type { DeskRailInset } from '../desk-tool.types'

/**
 * Asks the rail of the tools to sit this far from the edge of the window while the calling
 * component is mounted, such as to line up with what floats at the other edge of the page. The
 * rail sits flush while nothing asks.
 * @view user
 */
export function useDeskRailInset(inset: DeskRailInset) {
  const item = useMemo(() => ({ inset }), [inset])
  useRegisterItem(useDeskRailInsetStore, item)
}
