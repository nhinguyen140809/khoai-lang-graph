import { createRegistryStore } from '@/shared/lib/registry'

import type { DeskRailInset } from './desk-tool.types'

/** How far the pages ask the rail of the tools to sit from the edge; see `useDeskRailInset`. */
export const useDeskRailInsetStore = createRegistryStore<{ inset: DeskRailInset; order?: number }>()
