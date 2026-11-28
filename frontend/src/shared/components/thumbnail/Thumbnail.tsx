import { cn } from 'cn'
import type { ComponentProps, ReactNode } from 'react'

import { thumbnailStyleOf } from './thumbnail.utils'

/** How a thumbnail is drawn: a folder, a page of text, a diagram, or a portrait. */
export type ThumbnailLook = 'folder' | 'text' | 'diagram' | 'portrait'

/** The size of the mark on a thumbnail: what its callsite asks, small by default, so that an icon does not shout. */
export type ThumbnailMarkSize = 'sm' | 'md' | 'lg'

export interface ThumbnailProps extends Omit<ComponentProps<'div'>, 'title' | 'children'> {
  look: ThumbnailLook
  title: string
  /** The mark on the thumbnail, drawn by the callsite: the icon of its kind, the face of what it shows, or nothing at all. It fills the place its look gives it, at the size `markSize` asks. */
  children?: ReactNode
  markSize?: ThumbnailMarkSize
  /** The color of the paper of a thumbnail - the papers that rise out of a folder, the page of an item - paper white by default, the same in either theme. */
  paper?: string
  /** The text that the color of the thumbnail comes from. */
  seed: string
}

/** The classes the mark of a folder or of a page takes at each size: it sits at the top right of its thumbnail. */
const cornerMarkClasses = {
  sm: 'size-5',
  md: 'size-8',
  lg: 'size-12',
} as const satisfies Record<ThumbnailMarkSize, string>

/** The classes the mark of a portrait takes at each size: a square share of the height its frame has left over its title. */
const portraitMarkClasses = {
  sm: 'aspect-square h-3/5',
  md: 'aspect-square h-4/5',
  lg: 'aspect-square h-full',
} as const satisfies Record<ThumbnailMarkSize, string>

/** The papers that rise out of a folder while it is hovered, each a little higher and turned; they show what it holds and nothing more. */
const paperRises = [
  'group-hover/thumbnail:-translate-y-4 group-hover/thumbnail:-rotate-3',
  'group-hover/thumbnail:-translate-y-5',
  'group-hover/thumbnail:-translate-y-3.5 group-hover/thumbnail:rotate-3',
] as const

/** The glow of the thumbnail's color that rises around it while it is hovered. */
function ThumbnailGlow() {
  return (
    <span
      aria-hidden
      className="absolute inset-2 rounded-xl bg-(--thumbnail-color) opacity-0 blur-xl transition-opacity duration-300 group-hover/thumbnail:opacity-70 motion-reduce:transition-none"
    />
  )
}

/** A folder: one flat shape of one color, its mark at the top right, its title at the bottom left, and papers that rise out of it while it is hovered, paper white by default. */
function FolderThumbnail({
  look,
  title,
  children,
  markSize = 'sm',
  seed,
  paper,
  className,
  style,
  ...props
}: ThumbnailProps) {
  return (
    <div
      data-look={look}
      className={cn('group/thumbnail relative aspect-4/3 w-full', className)}
      style={{ ...thumbnailStyleOf(seed, paper), ...style }}
      {...props}
    >
      <ThumbnailGlow />
      {paperRises.map((rise) => (
        <span
          key={rise}
          aria-hidden
          className={cn(
            'absolute inset-x-3 top-4 bottom-1/3 rounded-md border bg-(--thumbnail-paper) shadow-xs transition-transform duration-300 ease-out motion-reduce:transition-none',
            rise,
          )}
        />
      ))}
      <span
        aria-hidden
        className="absolute top-0 left-0 h-6 w-2/5 rounded-t-lg bg-(--thumbnail-color)"
      />
      <div className="absolute inset-x-0 top-4 bottom-0 flex flex-col justify-between rounded-xl rounded-tl-none bg-(--thumbnail-color) p-2.5 text-secondary-foreground">
        <span
          data-slot="thumbnail-mark"
          className={cn('grid place-items-center', cornerMarkClasses[markSize], 'self-end')}
        >
          {children}
        </span>
        <span className="line-clamp-3 text-left text-3xs leading-tight font-semibold">{title}</span>
      </div>
    </div>
  )
}

/**
 * A page of text or a diagram: a card of paper that anchors its mark at its top right and its title at its
 * bottom left, as a folder anchors them. The border is solid for a page and dashed in the color of
 * the thumbnail for a diagram, both read from the `data-look` of the thumbnail.
 */
function PageThumbnail({
  look,
  title,
  children,
  markSize = 'sm',
  seed,
  paper,
  className,
  style,
  ...props
}: ThumbnailProps) {
  return (
    <div
      data-look={look}
      className={cn('group/thumbnail relative aspect-4/3 w-full', className)}
      style={{ ...thumbnailStyleOf(seed, paper), ...style }}
      {...props}
    >
      <ThumbnailGlow />
      <div className="absolute inset-0 flex flex-col justify-between rounded-md border border-border bg-(--thumbnail-paper) p-2.5 group-data-[look=diagram]/thumbnail:border-dashed group-data-[look=diagram]/thumbnail:border-(--thumbnail-color)">
        <span
          data-slot="thumbnail-mark"
          className={cn(
            'grid place-items-center self-end text-(--thumbnail-color)',
            cornerMarkClasses[markSize],
          )}
        >
          {children}
        </span>
        <span className="line-clamp-3 text-left text-3xs leading-tight font-semibold text-secondary-foreground">
          {title}
        </span>
      </div>
    </div>
  )
}

/**
 * A portrait: a card of one color, the mark of what it shows large upon it, and its title centered
 * below it. A face reads well upon it, whatever else a callsite draws.
 */
function PortraitThumbnail({
  look,
  title,
  children,
  markSize = 'sm',
  seed,
  className,
  style,
  ...props
}: ThumbnailProps) {
  return (
    <div
      data-look={look}
      className={cn('group/thumbnail relative aspect-4/3 w-full', className)}
      style={{ ...thumbnailStyleOf(seed), ...style }}
      {...props}
    >
      <ThumbnailGlow />
      <div className="absolute inset-0 flex flex-col rounded-xl bg-(--thumbnail-color) p-2.5 text-secondary-foreground">
        <div className="grid flex-1 place-items-center">
          <span
            data-slot="thumbnail-mark"
            className={cn('grid place-items-center', portraitMarkClasses[markSize])}
          >
            {children}
          </span>
        </div>
        <span className="line-clamp-2 text-center text-3xs leading-tight font-semibold">
          {title}
        </span>
      </div>
    </div>
  )
}

/** How each look is drawn: the thumbnail picks its view by its look, so that a new look is a new entry here. */
const thumbnailViews = {
  folder: FolderThumbnail,
  text: PageThumbnail,
  diagram: PageThumbnail,
  portrait: PortraitThumbnail,
} as const satisfies Record<ThumbnailLook, (props: ThumbnailProps) => ReactNode>

/**
 * One thumbnail of a grid or of a list: a drawing of a folder, of a page of text, of a diagram or
 * of a portrait, with the mark of its kind on it, at the size the call site asks (`markSize`, small
 * by default). The mark itself is drawn by the call site and passed as the children of the
 * thumbnail, so that a thumbnail knows a frame and a place for a mark, and not what a mark is: the
 * callsite draws the icon of its kind, or the face of what it shows. A folder is one flat shape of
 * one color: its mark at the top right, its title at the bottom left, and some papers that rise
 * out of it while it is hovered. A page and a diagram anchor their mark at the top right and
 * their title at the bottom left as a folder does, on paper: solid of border for a page, dashed
 * in the color of the thumbnail for a diagram. A portrait is a card of one color: its mark large
 * upon it, its title centered below it. The color is one of the
 * palette, by its seed, and a glow of that color rises around the thumbnail while it is hovered.
 * The thumbnail opens nothing itself; a link or a button wraps it.
 */
export function Thumbnail(props: ThumbnailProps) {
  const View = thumbnailViews[props.look]
  return <View {...props} />
}
