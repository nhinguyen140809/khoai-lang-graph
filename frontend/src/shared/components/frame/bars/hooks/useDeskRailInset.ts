'use client'

import { useMemo } from 'react'

import { useRegisterItem } from '@/shared/lib/registry'

import { useDeskRailInsetStore } from '../desk-rail-inset.store'
import type { DeskRailInset } from '../desk-tool.types'

/**
 * Asks the parts of the desk around the page to sit this far from the edge while the calling
 * component is mounted, such as to line up with what floats in the page: the rail of the tools,
 * or the top of the page in the arrangement that has the tools in its bar. While nothing asks,
 * the rail sits flush and the top of the page a little in.
 * @view user
 */
export function useDeskRailInset(inset: DeskRailInset) {
  const item = useMemo(() => ({ inset }), [inset])
  useRegisterItem(useDeskRailInsetStore, item)
}
