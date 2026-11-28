import { type FaceSpec, HumanFace } from '@/shared/components/face'
import {
  Thumbnail,
  ThumbnailGrid,
  ThumbnailIcon,
  ThumbnailList,
  type ThumbnailMarkSize,
  ThumbnailRow,
} from '@/shared/components/thumbnail'

import { documentBlockKinds, itemBlockKinds } from '../../../design-system.fixtures'
import type { CardEntry } from '../../../design-system.types'
import { SampleCard, SampleGroup } from '../../Sample'

/** The sizes a mark asks, that the samples below show. */
const markSizes = ['sm', 'md', 'lg'] as const satisfies readonly ThumbnailMarkSize[]

/** The face of a person, as the mark of a thumbnail: a spec that names nothing, drawn from its seed. */
const face: FaceSpec = { style: 'plain', parts: {}, colors: {} }

/**
 * The thumbnails that a folder shows, in a grid or in a list. The color of a folder comes from its
 * title, and the color of an item from its kind. A thumbnail draws whatever mark its callsite
 * passes it - here the icon of a kind, by its name, or the face of a person - at the size the call
 * site asks; a face reads small at the size of an icon, so its callsite asks one size up.
 */
export function ThumbnailsCard() {
  return (
    <SampleCard
      title="Thumbnails"
      description="A folder, a page of text and a diagram, each with its mark at its top right and its title at its bottom left, and a portrait: a card of one color, a large mark upon it and its title centered below. A thumbnail draws whatever mark its callsite passes it - the icon of a kind by its name, or the face of what it shows, free of the round frame of an avatar, straight on the card - at the size the call site asks: small, medium or large. A face reads small at the size of an icon, so its callsite asks one size up. The paper of a thumbnail - the papers that rise out of a folder while it is hovered, and the page of an item - is paper white in either theme, or the color its callsite names. The callsite lays its thumbnails out itself: in a grid, or in a list that names the size of every drawing once, so the titles stand in one line."
      className="flex flex-col gap-6"
    >
      <SampleGroup label="The three looks, with and without a mark">
        <ThumbnailGrid>
          <Thumbnail look="folder" title="Folder" seed="Folder" />
          <Thumbnail look="folder" title="Interviewees" seed="Interviewees">
            <ThumbnailIcon name="users" />
          </Thumbnail>
          <Thumbnail look="folder" title="Folder, amber papers" seed="Papers" paper="#fde68a">
            <ThumbnailIcon name="lightbulb" />
          </Thumbnail>
          <Thumbnail look="text" title="Page, amber paper" seed="Papers" paper="#fde68a">
            <ThumbnailIcon name="file-text" />
          </Thumbnail>
          <Thumbnail look="text" title="Page" seed="page" />
          <Thumbnail look="text" title="Interviewee" seed="persona">
            <ThumbnailIcon name="user" />
          </Thumbnail>
          <Thumbnail look="diagram" title="Diagram" seed="diagram" />
          <Thumbnail look="diagram" title="Diagram with icon" seed="diagram">
            <ThumbnailIcon name="diagram" />
          </Thumbnail>
        </ThumbnailGrid>
      </SampleGroup>
      <SampleGroup label="The mark at each size: an icon, and the face of a person">
        <ThumbnailGrid>
          {markSizes.map((markSize) => (
            <Thumbnail
              key={`icon-${markSize}`}
              look="text"
              title={`Icon ${markSize}`}
              seed="persona"
              markSize={markSize}
            >
              <ThumbnailIcon name="user" />
            </Thumbnail>
          ))}
          {markSizes.map((markSize) => (
            <Thumbnail
              key={`face-${markSize}`}
              look="text"
              title={`Face ${markSize}`}
              seed="persona"
              markSize={markSize}
            >
              <HumanFace seed="ada" spec={face} frame="none" />
            </Thumbnail>
          ))}
          {markSizes.map((markSize) => (
            <Thumbnail
              key={`folder-${markSize}`}
              look="folder"
              title={`Folder ${markSize}`}
              seed="Folder"
              markSize={markSize}
            >
              <HumanFace seed="ada" spec={face} frame="none" />
            </Thumbnail>
          ))}
        </ThumbnailGrid>
      </SampleGroup>
      <SampleGroup label="One item three ways: by the icon of its kind, by its avatar in place of the icon, and as a portrait">
        <ThumbnailGrid>
          <Thumbnail look="text" title="Minh" seed="persona">
            <ThumbnailIcon name="user" />
          </Thumbnail>
          <Thumbnail look="text" title="Minh" seed="persona" markSize="md">
            <HumanFace seed="PER-001" spec={face} frame="none" />
          </Thumbnail>
          <Thumbnail look="portrait" title="Minh" seed="persona" markSize="lg">
            <HumanFace seed="PER-001" spec={face} frame="none" />
          </Thumbnail>
        </ThumbnailGrid>
      </SampleGroup>
      <SampleGroup label="The documents of the workflow: a folder when it holds items, a page when it holds only text">
        <ThumbnailGrid>
          {documentBlockKinds.map(({ kind, title, icon, look }) => (
            <Thumbnail key={kind} look={look} title={title} seed={title}>
              <ThumbnailIcon name={icon} />
            </Thumbnail>
          ))}
        </ThumbnailGrid>
      </SampleGroup>
      <SampleGroup label="The items of the workflow, colored by their kind">
        <ThumbnailGrid>
          {itemBlockKinds.map(({ kind, title, icon, look }) => (
            <Thumbnail key={kind} look={look} title={title} seed={kind}>
              <ThumbnailIcon name={icon} />
            </Thumbnail>
          ))}
        </ThumbnailGrid>
      </SampleGroup>
      <SampleGroup label="A portrait: a large mark upon a card of one color, its title centered below">
        <ThumbnailGrid>
          {markSizes.map((markSize) => (
            <Thumbnail
              key={`portrait-${markSize}`}
              look="portrait"
              title={`Portrait ${markSize}`}
              seed="persona"
              markSize={markSize}
            >
              <HumanFace seed="ada" spec={face} frame="none" />
            </Thumbnail>
          ))}
          <Thumbnail look="portrait" title="Interviewees" seed="Folder">
            <ThumbnailIcon name="users" />
          </Thumbnail>
        </ThumbnailGrid>
      </SampleGroup>
      <SampleGroup label="A list: a small drawing of each look beside its title, every drawing at the size the list names">
        <ThumbnailList markSize="md">
          <ThumbnailRow look="folder" title="Interviewees" seed="Interviewees">
            <ThumbnailIcon name="users" />
          </ThumbnailRow>
          <ThumbnailRow look="text" title="Interviewee" seed="persona">
            <ThumbnailIcon name="user" />
          </ThumbnailRow>
          <ThumbnailRow look="text" title="Minh, a persona" seed="persona">
            <HumanFace seed="ada" spec={face} frame="none" />
          </ThumbnailRow>
          <ThumbnailRow look="diagram" title="Diagram" seed="diagram">
            <ThumbnailIcon name="diagram" />
          </ThumbnailRow>
          <ThumbnailRow look="portrait" title="Portrait of Minh" seed="persona">
            <HumanFace seed="ada" spec={face} frame="none" />
          </ThumbnailRow>
        </ThumbnailList>
      </SampleGroup>
    </SampleCard>
  )
}

export const thumbnailsCardEntry = {
  id: 'thumbnails',
  label: 'Thumbnails',
  section: 'identity',
  span: 12,
  keywords:
    'thumbnail folder file preview mark portrait list row Thumbnail ThumbnailGrid ThumbnailIcon ThumbnailList ThumbnailRow',
  View: ThumbnailsCard,
} satisfies CardEntry
