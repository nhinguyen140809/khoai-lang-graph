'use client'

import type { FolderThumbnail } from '@/modules/artifact/entities'
import { HumanFace } from '@/shared/components/face'
import { Thumbnail, ThumbnailGrid, ThumbnailIcon } from '@/shared/components/thumbnail'

import type { ReaderHref } from '../reader.types'
import { viewOfThumbnail } from '../reader.utils'
import { ReaderLink } from './ReaderParts'

/** The thumbnails of a folder of a document in a grid, each a link that opens it in the reader. */
export function ReaderThumbnails({
  thumbnails,
  artifactId,
  hrefOf,
}: {
  thumbnails: readonly FolderThumbnail[]
  artifactId: string
  hrefOf: ReaderHref
}) {
  return (
    <ThumbnailGrid>
      {thumbnails.map((thumbnail) => (
        <ReaderLink
          key={thumbnail.id}
          href={hrefOf(viewOfThumbnail(thumbnail.target, artifactId))}
          className="rounded-md hover:no-underline"
        >
          <FolderThumbnailCard thumbnail={thumbnail} />
        </ReaderLink>
      ))}
    </ThumbnailGrid>
  )
}

/**
 * One thumbnail of the grid of a folder. The mark of what it shows is drawn here, not by the
 * thumbnail: the face of the item where its kind names one, else the icon of its kind. A face
 * reads small at the size of an icon, so it asks one size up.
 */
function FolderThumbnailCard({ thumbnail }: { thumbnail: FolderThumbnail }) {
  return (
    <Thumbnail
      look={thumbnail.look}
      title={thumbnail.title}
      seed={thumbnail.seed}
      markSize={thumbnail.avatar?.spec != null ? 'md' : 'sm'}
    >
      {thumbnail.avatar?.spec != null ? (
        <HumanFace seed={thumbnail.avatar.seed} spec={thumbnail.avatar.spec} frame="none" />
      ) : (
        <ThumbnailIcon name={thumbnail.icon} />
      )}
    </Thumbnail>
  )
}
