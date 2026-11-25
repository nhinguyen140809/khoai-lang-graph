'use client'

import { cn } from 'cn'
import type { ComponentProps, ReactNode } from 'react'

import { Glow } from '@/shared/components/animation'
import { Button } from '@/shared/components/ui/button'
import { Card } from '@/shared/components/ui/card'
import { Code } from '@/shared/components/ui/code'
import type { FloatingMaterial } from '@/shared/components/ui/floating-surface'
import { FloatingSurface } from '@/shared/components/ui/floating-surface'
import { Surface } from '@/shared/components/ui/surface'

import type { CardEntry } from '../../../design-system.types'
import { SampleCard, SampleGroup, SampleLabel } from '../../Sample'

type GlowSpec = Omit<ComponentProps<typeof Glow>, 'children'>

/** The words the reading panel of the bench holds, long enough to judge the panel it sits in. */
const sampleText =
  'The analysis lists the requirements that the interviews produced, with the evidence behind each one.'

/** One candidate background of the direction: its name, and the glows that paint it, or the
 * picture behind it instead. */
interface BackgroundCandidate {
  name: string
  glows: GlowSpec[]
  /** The address of a picture that sits behind the surfaces, in place of the glows. */
  picture?: string
}

/*
 * The candidates of the bench, one hue family and weak, kept here until one of them is chosen.
 * Every candidate stands still: a background that is always on does not move, both for the eye
 * and for the glass that would have to blur it again on every frame. `blue and yellow` is the
 * pair of the primary and the secondary color that the pages of today sit on, kept here to
 * compare how much louder it reads than the glows of one hue.
 */

/** What every glow of the bench shares: the softest blur, and no entrance and no motion, for a
 * background that is always on does not come in and does not move. */
const permanentGlow = { blur: 'xl', entrance: 'none', motion: 'none' } as const

const oneBlueGlow: BackgroundCandidate = {
  name: 'one blue glow',
  glows: [
    {
      ...permanentGlow,
      color: 'primary',
      strength: 10,
      shape: 'ellipse',
      size: 'xl',
      rotate: -15,
      className: 'absolute top-0 left-1/2 -translate-x-1/2 -translate-y-1/3',
    },
  ],
}

const twoBlueGlows: BackgroundCandidate = {
  name: 'two blue glows',
  glows: [
    {
      ...permanentGlow,
      color: 'primary',
      strength: 10,
      shape: 'ellipse',
      size: 'xl',
      rotate: -15,
      className: 'absolute top-0 left-0 -translate-x-1/4 -translate-y-1/3',
    },
    {
      ...permanentGlow,
      color: 'primary',
      strength: 8,
      shape: 'blob',
      size: 'lg',
      rotate: 20,
      className: 'absolute right-0 bottom-0 translate-x-1/4 translate-y-1/4',
    },
  ],
}

const blueAndYellow: BackgroundCandidate = {
  name: 'blue and yellow',
  glows: [
    {
      ...permanentGlow,
      color: 'primary',
      strength: 15,
      shape: 'ellipse',
      size: 'xl',
      rotate: -15,
      className: 'absolute top-0 left-0 -translate-x-1/4 -translate-y-1/3',
    },
    {
      ...permanentGlow,
      color: 'secondary',
      strength: 20,
      shape: 'blob',
      size: 'lg',
      rotate: 20,
      className: 'absolute right-0 bottom-0 translate-x-1/4 translate-y-1/4',
    },
  ],
}

/** A picture behind the surfaces, the asset pasted into the repo: the glass of the direction has
 * the most to blur over it, and one picture serves both themes. */
const wallpaper: BackgroundCandidate = {
  name: 'wallpaper',
  glows: [],
  picture: '/glass-bg.jpg',
}

/** The glass materials of the direction, one word each: `glass` shows the most of what floats
 * under it, `mist` less, and `frost` the least, for the small surfaces that hold words a person
 * reads. Their tint and their blur come from the tokens of their name. */
const glassMaterials = ['glass', 'mist', 'frost'] as const satisfies readonly FloatingMaterial[]

/** The values of each material, written out for the eye to compare them knowingly; they mirror
 * the tokens of `tokens.css`, so change them there and here together. */
const materialValues: Record<(typeof glassMaterials)[number], string> = {
  glass: '45% of the page in light, 60% in dark, 16px of blur',
  mist: '60% of the page in light, 75% in dark, 8px of blur',
  frost: '75% of the page in light, 90% in dark, 4px of blur',
}

/** The fills of a card of the bench, on the picture: the fill of a card of today, and the three
 * glass materials through the `material` prop of the card. */
const cardFills = ['default', 'glass', 'mist', 'frost'] as const

/** The kinds of a surface of the bench, one canvas each: the fill of the page, the fill of a
 * popover, and the glass of the direction, which takes the recipe of the `glass` variant of
 * `FloatingSurface` on a panel of its own. */
const surfaceKinds: { name: string; className: string | undefined }[] = [
  { name: 'default', className: undefined },
  { name: 'popover', className: 'bg-popover text-popover-foreground' },
  {
    name: 'glass',
    className: 'surface-glass',
  },
]

/** The candidates of the bench, in reading order; the two quiet pools are the working one. */
const candidates: BackgroundCandidate[] = [oneBlueGlow, twoBlueGlows, blueAndYellow, wallpaper]

/**
 * The canvas of the bench: the window of an app shrunk into a card, with a candidate background
 * of the direction behind what floats on it. The glows and the grain sit behind the content, as
 * the backdrop of a page does, and the canvas clips what goes past its edge.
 */
function Canvas({
  glows = [],
  picture,
  className,
  children,
}: {
  glows?: readonly GlowSpec[]
  picture?: string | undefined
  className?: string
  children: ReactNode
}) {
  return (
    <div
      className={cn('relative isolate overflow-hidden rounded-lg border bg-background', className)}
    >
      {picture !== undefined ? (
        // A picture carries a texture of its own, so no grain lies over it. The page that shows
        // it exists only in development, so the image needs no loader of its own.
        // eslint-disable-next-line @next/next/no-img-element
        <img
          alt=""
          src={picture}
          className="pointer-events-none absolute inset-0 -z-10 size-full object-cover"
        />
      ) : (
        <>
          <div aria-hidden className="pointer-events-none absolute inset-0 -z-10">
            {glows.map((glow, index) => (
              <Glow key={index} {...glow} />
            ))}
          </div>
          {/* The grain is a layer of its own beside the glows, so that it blends with the page
              under them. */}
          <div aria-hidden className="pointer-events-none absolute inset-0 -z-10 noise" />
        </>
      )}
      {children}
    </div>
  )
}

/**
 * The developer view of the bench: opaque panels a hair of a gutter apart, and even what floats
 * over them opaque, for the reading text sits on a fill of its own. The bar sits over the gutter
 * at the same place as the glass bar of the user view, so the two materials compare.
 */
function TightIslands() {
  return (
    <div className="relative flex h-full flex-col gap-1.5 p-1.5">
      <Surface className="flex items-center gap-2 px-3 py-2">
        <p className="text-sm font-medium">khoai / mentor platform</p>
        <p className="ms-auto text-xs text-muted-foreground">run 12</p>
      </Surface>
      <div className="flex min-h-0 flex-1 gap-1.5">
        <Surface as="aside" className="flex w-2/5 flex-col gap-1.5 p-3">
          <p className="text-sm font-medium">Threads</p>
          <p className="text-xs text-muted-foreground">Mentor matching</p>
          <p className="text-xs text-muted-foreground">Interview notes</p>
          <p className="text-xs text-muted-foreground">Weekly report</p>
        </Surface>
        <Surface className="min-w-0 flex-1 p-3">
          <p className="text-sm leading-relaxed">{sampleText}</p>
        </Surface>
      </div>
      <FloatingSurface placement="bottom-center" offset="sm" size="sm">
        <Button size="sm" variant="ghost">
          Copy
        </Button>
      </FloatingSurface>
    </div>
  )
}

/**
 * The user view of the bench: wide gutters between the surfaces and the edges, and glass on what
 * floats. The glass bar sits over the gutter between the two surfaces, where the background
 * shows through it: over an opaque fill, a blur has nothing to blur.
 */
function WideIslands() {
  return (
    <div className="relative flex h-full min-h-0 gap-4 p-4">
      <Surface as="aside" className="flex w-2/5 flex-col gap-2 p-5">
        <p className="font-heading text-base font-semibold">Mentor platform</p>
        <p className="text-sm leading-relaxed text-muted-foreground">
          The interviews of the week, and what they led to.
        </p>
      </Surface>
      <Surface className="min-w-0 flex-1 p-5">
        <p className="text-sm leading-relaxed">{sampleText}</p>
      </Surface>
      <FloatingSurface
        placement="bottom-center"
        offset="sm"
        size="sm"
        material="glass"
        className="flex items-center gap-1"
      >
        <Button size="sm" variant="ghost">
          Copy
        </Button>
        <Button size="sm" variant="ghost">
          Read aloud
        </Button>
      </FloatingSurface>
    </div>
  )
}

export function FloatingLayoutCard() {
  return (
    <SampleCard
      title="Floating layout"
      description={
        <>
          The bench of the floating direction: a background that runs the full width of the window,
          and surfaces that float on it with gutters between them and the edges. A candidate
          background is glows of the interface colors that stand still, or a picture; the fills stay
          in this card until one of them is chosen. The vocabulary on it is <Code>Surface</Code>{' '}
          panels, the kinds of a surface, and what floats in glass: the tight gutters and the opaque
          panels are the developer view, the wide gutters and the glass the user view.
        </>
      }
      className="flex flex-col gap-4"
    >
      <SampleGroup label="backgrounds: one hue family, weak, still; blue and yellow to compare">
        <div className="grid grid-cols-4 gap-2">
          {candidates.map((candidate) => (
            <Canvas key={candidate.name} glows={candidate.glows} className="h-24">
              <SampleLabel className="absolute bottom-1.5 left-2">{candidate.name}</SampleLabel>
            </Canvas>
          ))}
        </div>
      </SampleGroup>
      <SampleGroup label="the kinds of a surface, over the working background">
        <div className="grid grid-cols-3 gap-2">
          {surfaceKinds.map((kind) => (
            <Canvas key={kind.name} glows={twoBlueGlows.glows} className="h-40">
              <div className="flex h-full p-4">
                <Surface className={cn('flex min-h-0 flex-1 flex-col gap-2 p-4', kind.className)}>
                  <SampleLabel>{kind.name}</SampleLabel>
                  <p className="text-sm leading-relaxed">
                    The requirements that the interviews produced.
                  </p>
                </Surface>
              </div>
            </Canvas>
          ))}
        </div>
      </SampleGroup>
      <SampleGroup label="the glass materials, on the picture: how much shows through, how much blurs">
        <div className="grid grid-cols-3 gap-2">
          {glassMaterials.map((material) => (
            <Canvas key={material} picture={wallpaper.picture} className="h-64">
              <FloatingSurface
                placement="bottom-center"
                offset="sm"
                size="lg"
                material={material}
                className="flex w-full flex-col gap-2"
              >
                <SampleLabel>{material}</SampleLabel>
                <p className="text-3xs text-muted-foreground">{materialValues[material]}</p>
                <p className="text-sm leading-relaxed">{sampleText}</p>
              </FloatingSurface>
            </Canvas>
          ))}
        </div>
      </SampleGroup>
      <SampleGroup label="the card, in every fill: its own, and the three materials">
        <div className="grid grid-cols-4 gap-2">
          {cardFills.map((fill) => (
            <Canvas key={fill} picture={wallpaper.picture} className="h-48">
              <div className="flex h-full p-4">
                <Card
                  className="flex min-h-0 flex-1 flex-col gap-2 p-4"
                  {...(fill !== 'default' ? { material: fill } : {})}
                >
                  <SampleLabel>{fill}</SampleLabel>
                  <p className="text-sm leading-relaxed">
                    The requirements that the interviews produced.
                  </p>
                </Card>
              </div>
            </Canvas>
          ))}
        </div>
      </SampleGroup>
      <SampleGroup label="developer view: a hair of a gutter, opaque panels">
        <Canvas glows={twoBlueGlows.glows} className="h-64">
          <TightIslands />
        </Canvas>
      </SampleGroup>
      <SampleGroup label="user view: wide gutters, glass on what floats, on the picture">
        <Canvas picture={wallpaper.picture} className="h-64">
          <WideIslands />
        </Canvas>
      </SampleGroup>
    </SampleCard>
  )
}

export const floatingLayoutCardEntry = {
  id: 'floating-layout',
  label: 'Floating layout',
  section: 'layers',
  span: 8,
  keywords: 'floating layout background gutter glass glow bench canvas Surface FloatingSurface',
  View: FloatingLayoutCard,
} satisfies CardEntry
