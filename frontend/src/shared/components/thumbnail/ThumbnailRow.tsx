import { cn } from 'cn'
import { useContext } from 'react'

import type { ThumbnailMarkSize, ThumbnailProps } from './Thumbnail'
import { thumbnailStyleOf } from './thumbnail.utils'
import { ThumbnailListMarkSize } from './ThumbnailList'

/** The classes the mark of a row takes at each size: a square beside the title, that does not grow with the row. */
const rowMarkClasses = {
  sm: 'size-7',
  md: 'size-9',
  lg: 'size-12',
} as const satisfies Record<ThumbnailMarkSize, string>

/**
 * One thumbnail of a list: a small drawing of its look beside its title, one row tall, with its
 * mark on the drawing. A folder and a portrait are a tile of the color of the row; a page and a
 * diagram are a tile of paper, the diagram with a dashed border in the color of the row, both
 * read from the `data-look` of the row. Its drawing takes the size its list names, or its own when it
 * names one. Like every thumbnail, it draws the mark its callsite passes it. The row opens nothing
 * itself; a link or a button wraps it.
 */
export function ThumbnailRow({
  look,
  title,
  children,
  markSize,
  seed,
  paper,
  className,
  style,
  ...props
}: ThumbnailProps) {
  const sizeOfList = useContext(ThumbnailListMarkSize)
  const size: ThumbnailMarkSize = markSize ?? sizeOfList ?? 'sm'
  return (
    <div
      data-look={look}
      className={cn(
        'group/thumbnail flex items-center gap-3 rounded-lg p-1.5 pr-3 text-left transition-colors hover:bg-accent/50',
        className,
      )}
      style={{ ...thumbnailStyleOf(seed, paper), ...style }}
      {...props}
    >
      <span
        data-slot="thumbnail-mark"
        className={cn(
          'grid shrink-0 place-items-center rounded-md border border-border bg-(--thumbnail-paper) text-(--thumbnail-color)',
          'group-data-[look=folder]/thumbnail:border-transparent group-data-[look=folder]/thumbnail:bg-(--thumbnail-color) group-data-[look=folder]/thumbnail:text-secondary-foreground',
          'group-data-[look=diagram]/thumbnail:border-dashed group-data-[look=diagram]/thumbnail:border-(--thumbnail-color)',
          'group-data-[look=portrait]/thumbnail:border-transparent group-data-[look=portrait]/thumbnail:bg-(--thumbnail-color) group-data-[look=portrait]/thumbnail:text-secondary-foreground',
          rowMarkClasses[size],
        )}
      >
        {children}
      </span>
      <span className="min-w-0 flex-1 truncate text-sm font-medium">{title}</span>
    </div>
  )
}
