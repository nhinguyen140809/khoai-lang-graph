import { cn } from 'cn'
import { type ComponentProps, createContext } from 'react'

import type { ThumbnailMarkSize } from './Thumbnail'

/**
 * The size of the drawing of the rows of one list, that the list names for them all at once: a row
 * that names none of its own takes it, so that every row of the list stands at one height and the
 * titles draw one straight line.
 */
export const ThumbnailListMarkSize = createContext<ThumbnailMarkSize | undefined>(undefined)

/**
 * The list that the thumbnails of a folder sit in, one row under the other, with room for the hover
 * of a row. The list names the size of the drawing of every row at once (`markSize`), so that the
 * rows draw one straight line; a row can still name its own.
 */
export function ThumbnailList({
  markSize,
  className,
  children,
  ...props
}: ComponentProps<'div'> & { markSize?: ThumbnailMarkSize }) {
  return (
    <div className={cn('flex flex-col gap-1', className)} {...props}>
      <ThumbnailListMarkSize value={markSize}>{children}</ThumbnailListMarkSize>
    </div>
  )
}
