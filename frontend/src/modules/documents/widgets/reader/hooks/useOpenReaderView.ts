'use client'

import { usePathname, useRouter, useSearchParams } from 'next/navigation'

import { routeOfAddress } from '@/shared/routes'

import type { ReaderView } from '../reader.types'
import { readerAddress, readerClosedAddress } from '../reader.utils'

/**
 * Opens the reader of the page on a view, by naming it in the query of the page. It adds a step
 * to the history, so that Back closes the reader; `hrefOf` gives the address for a link. The
 * query of the page keeps everything the reader does not own, such as the mode of the work area.
 * A component that calls it needs a Suspense boundary above it, since the query is read in the
 * browser.
 */
export function useOpenReaderView() {
  const router = useRouter()
  const pathname = usePathname()
  const query = useSearchParams()
  const hrefOf = (view: ReaderView) => routeOfAddress(readerAddress(pathname, view, query))

  return {
    hrefOf,
    open: (view: ReaderView) => {
      router.push(hrefOf(view), { scroll: false })
    },
    close: () => {
      router.replace(routeOfAddress(readerClosedAddress(pathname, query)), { scroll: false })
    },
  }
}
