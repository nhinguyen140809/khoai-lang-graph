'use client'

import { useSearchParams } from 'next/navigation'

import { useIsMobile } from '@/shared/lib/viewport'
import { readerRouteParams } from '@/shared/routes'

/**
 * Whether the reader is open beside the chat: the query of the page names what it shows, and the
 * screen is wide enough for it to share the width, which takes the room of the work area. On a
 * narrow screen the reader opens over the chat instead, and the room around the stack stays as
 * it was.
 */
export function useReaderBeside(): boolean {
  const isMobile = useIsMobile()
  const query = useSearchParams()

  return !isMobile && readerRouteParams.some((name) => query.has(name))
}
