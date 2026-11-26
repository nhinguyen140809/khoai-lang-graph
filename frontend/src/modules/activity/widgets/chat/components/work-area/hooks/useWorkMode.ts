'use client'

import { usePathname, useRouter, useSearchParams } from 'next/navigation'

import { routeOfAddress, RouteParam, workModeOf } from '@/shared/routes'

import { workAddressOf } from '../work-area.utils'

/**
 * The mode of the work area of the chat of a project, which the query of the page names, so that a
 * reload or a shared link shows the same mode. Opening the playground adds a step to the history,
 * so that Back leaves the playground, as it closes the reader; coming back to the chat replaces the
 * address, which leaves no step of its own. A component that calls it needs a Suspense boundary
 * above it, since the address is read in the browser.
 */
export function useWorkMode() {
  const params = useSearchParams()
  const pathname = usePathname()
  const router = useRouter()
  const mode = workModeOf(params.get(RouteParam.Work))

  return {
    mode,
    isPlayground: mode === 'playground',
    toggle: () => {
      const next = mode === 'chat' ? 'playground' : 'chat'
      const href = routeOfAddress(workAddressOf(pathname, params, next))
      if (next === 'playground') router.push(href, { scroll: false })
      else router.replace(href, { scroll: false })
    },
  }
}
