'use client'

import { useRegisteredItems } from '@/shared/lib/registry'

import { useDeskRailInsetStore } from '../desk-rail-inset.store'
import type { DeskRailInset } from '../desk-tool.types'

/** How far the pages ask the parts of the desk to sit from the edge (`useDeskRailInset`); undefined while none asks. */
export function useRegisteredDeskRailInset(): DeskRailInset | undefined {
  return useRegisteredItems(useDeskRailInsetStore)[0]?.inset
}
