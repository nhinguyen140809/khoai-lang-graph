import { thumbnailIcons } from './thumbnail.constants'

/**
 * The icon that a kind names, as the mark of its thumbnail: nothing for a name that is not known.
 * A thumbnail draws whatever mark it is given, so its callsite draws the icon of the kind of what
 * it shows with this, or the face of what it shows.
 */
export function ThumbnailIcon({
  name,
  className,
}: {
  name: string | null | undefined
  className?: string
}) {
  const Icon = thumbnailIcons[name ?? '']
  return Icon === undefined ? null : <Icon aria-hidden className={className} />
}
