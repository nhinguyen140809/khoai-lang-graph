'use client'

import { useRegisteredItems } from '@/shared/lib/registry'

import { useDeskRailInsetStore } from '../desk-rail-inset.store'
import type { DeskRailInset } from '../desk-tool.types'

/** How far the pages ask the rail of the tools to sit from the edge (`useDeskRailInset`); flush while none asks. */
export function useRegisteredDeskRailInset(): DeskRailInset {
  return useRegisteredItems(useDeskRailInsetStore)[0]?.inset ?? 'none'
}
