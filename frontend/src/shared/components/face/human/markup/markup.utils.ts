import {
  element,
  expandUses,
  type MarkupNode,
  parseMarkup,
  pickMarkup,
  withAttributes,
} from '@/shared/lib/markup'

import { placeholderOf, tokenVar } from '../catalog/catalog.utils'
import { faceArt, faceCatalog, faceCrop } from '../human-face.constants'

/** The id of the place of the eyes in the markup of a face: the eyes are not in it, they are put there by the page, which changes them while the face moves. */
export const eyesSlotId = 'human-face-eyes-slot'

/** The id of the place of the mouth in the markup of a face: the mouth is not in it either, the page draws it and changes it with the mood and with speech. */
export const mouthSlotId = 'human-face-mouth-slot'

/** The id of the place of the eyebrows in the markup of a face: they are drawn by the page too, which raises and draws them together with the mood. */
export const eyebrowsSlotId = 'human-face-eyebrows-slot'

/** The id of the place that a `use` of a part of the face leaves, when the page draws the part in it; none for the parts that the art draws. */
function slotOf(id: string): string | undefined {
  const [part] = id.split('-')
  const slots: Record<string, string> = {
    eyes: eyesSlotId,
    mouth: mouthSlotId,
    eyebrows: eyebrowsSlotId,
  }
  return part === undefined ? undefined : slots[part]
}

/**
 * A drawing of the art as the tree of one picture of the face, cropped to the head, with each part
 * in the place it is drawn in: every `use` that the art places a part with stands for the part
 * itself, except the ones that the page draws (the eyes, the mouth, the eyebrows), which leave a
 * place to fill at render. The groups that the definitions draw once leave with it, and the masks
 * that parts are cut by stay; the clip that held the whole drawing goes, for the viewBox crops
 * the picture instead.
 */
export function faceTree(svg: string): MarkupNode[] {
  const [root] = parseMarkup(svg)
  if (root === undefined) return []
  const definitions = root.children.find((child) => child.tag === 'defs')
  const body = root.children.filter((child) => child !== definitions)
  const groups = new Map(
    pickMarkup(definitions?.children ?? [], (node) => node.tag === 'g').map(
      (group) => [group.attributes.id ?? '', group.children] as const,
    ),
  )
  const masks = (definitions?.children ?? []).filter((child) => child.tag === 'mask')
  const attributes: Record<string, string> = {
    ...root.attributes,
    viewBox: faceCrop,
    class: 'size-full',
  }
  delete attributes.width
  delete attributes.height
  return [
    element('svg', attributes, [
      ...(masks.length === 0 ? [] : [element('defs', {}, expandUses(masks, groups, { slotOf }))]),
      ...expandUses(uncropped(body), groups, { slotOf }),
    ]),
  ]
}

/** The drawing with the clip that held it let go, for the viewBox crops the picture instead: the first clip that it holds. */
function uncropped(body: readonly MarkupNode[]): MarkupNode[] {
  const clip = pickMarkup(body, (node) => node.attributes['clip-path'] !== undefined)[0]
  if (clip === undefined) return [...body]
  return withAttributes(body, (node) => {
    if (node !== clip) return node.attributes
    const attributes = { ...node.attributes }
    delete attributes['clip-path']
    return attributes
  })
}

/** The role that each stand-in color of the art stands for, until the token of the face replaces it. */
const roleOfFill = new Map(
  faceCatalog.colors.map(({ role }) => [placeholderOf(role), role] as const),
)

/** The stand-in colors of a picture replaced by the custom properties of the tokens that the roles are drawn in, so that the paint itself reads its value from the style sheet. */
export function paintTokens(
  nodes: readonly MarkupNode[],
  tokens: Readonly<Record<string, string>>,
): MarkupNode[] {
  return withAttributes(nodes, ({ attributes }) => {
    const role = attributes.fill === undefined ? undefined : roleOfFill.get(attributes.fill)
    if (role === undefined) return attributes
    return { ...attributes, fill: tokenVar(role, tokens[role] ?? '') }
  })
}

/** One drawing of a part of the art, from the art of its variants, painted with the stand-in color of its role. */
export function layerOf(part: string, art: string): MarkupNode[] {
  const parts = faceArt.components as Record<
    string,
    { variants: Record<string, { elements: { attributes: { d: string } }[] }> }
  >
  const variants = parts[part]?.variants ?? {}
  return (variants[art]?.elements ?? []).map((one) =>
    element('path', { d: one.attributes.d, fill: placeholderOf(part), 'fill-rule': 'evenodd' }),
  )
}
