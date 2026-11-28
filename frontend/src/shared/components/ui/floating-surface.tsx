import { cn } from 'cn'
import * as React from 'react'

import { type Tone, toneClasses } from '@/shared/lib/tone'

import { Surface } from './surface'

/**
 * Where in the containing area the surface floats: at a corner, or in the middle of the top or
 * the bottom edge.
 */
type FloatingPlacement =
  'top-left' | 'top-center' | 'top-right' | 'bottom-left' | 'bottom-center' | 'bottom-right'

/** How far the surface sits from the edges of its placement. */
type FloatingOffset = 'none' | 'sm' | 'default' | 'lg'

/** The role of the surface: the page, or a popover. */
type FloatingVariant = 'default' | 'popover'

/** The fill of the surface: one of the glass materials, which take their tint and their blur
 * from the tokens of their name. */
type FloatingMaterial = 'glass' | 'mist' | 'frost'

/** The padding inside the surface and the rounding of its corners, both growing with the size;
 * `none` leaves the padding to what the surface holds. */
type FloatingSize = 'none' | 'sm' | 'default' | 'lg'

// Tailwind cannot see classes put together at run time, so every placement at every offset is
// written out: the columns are the spacing scale, and only the edges of the placement are set. A
// middle sits at the center of its edge, whatever its width.
const placementStyles: Record<FloatingOffset, Record<FloatingPlacement, string>> = {
  none: {
    'top-left': 'left-0 top-0',
    'top-center': 'top-0 left-1/2 -translate-x-1/2',
    'top-right': 'right-0 top-0',
    'bottom-left': 'bottom-0 left-0',
    'bottom-center': 'bottom-0 left-1/2 -translate-x-1/2',
    'bottom-right': 'bottom-0 right-0',
  },
  sm: {
    'top-left': 'left-2 top-2',
    'top-center': 'top-2 left-1/2 -translate-x-1/2',
    'top-right': 'right-2 top-2',
    'bottom-left': 'bottom-2 left-2',
    'bottom-center': 'bottom-2 left-1/2 -translate-x-1/2',
    'bottom-right': 'bottom-2 right-2',
  },
  default: {
    'top-left': 'left-4 top-4',
    'top-center': 'top-4 left-1/2 -translate-x-1/2',
    'top-right': 'right-4 top-4',
    'bottom-left': 'bottom-4 left-4',
    'bottom-center': 'bottom-4 left-1/2 -translate-x-1/2',
    'bottom-right': 'bottom-4 right-4',
  },
  lg: {
    'top-left': 'left-6 top-6',
    'top-center': 'top-6 left-1/2 -translate-x-1/2',
    'top-right': 'right-6 top-6',
    'bottom-left': 'bottom-6 left-6',
    'bottom-center': 'bottom-6 left-1/2 -translate-x-1/2',
    'bottom-right': 'bottom-6 right-6',
  },
}

const variantStyles: Record<FloatingVariant, string> = {
  default: 'bg-background',
  popover:
    'bg-(--surface-mist-tint) supports-backdrop-filter:backdrop-blur-(--surface-mist-blur) text-popover-foreground',
}

// The fill of each material: a bg utility and not the shared `surface-*` class, for the base of
// the Surface carries `bg-background`, and only a rival of its own group replaces it in the
// merge. The tokens it reads are the same that the class of the material's name reads.
const materialStyles: Record<FloatingMaterial, string> = {
  glass: 'bg-(--surface-glass-tint) supports-backdrop-filter:backdrop-blur-(--surface-glass-blur)',
  mist: 'bg-(--surface-mist-tint) supports-backdrop-filter:backdrop-blur-(--surface-mist-blur)',
  frost: 'bg-(--surface-frost-tint) supports-backdrop-filter:backdrop-blur-(--surface-frost-blur)',
}

// The padding of each size, and the rounding of the surface with it: a bigger surface rounds
// wider, as components do across the design system.
const sizeStyles: Record<FloatingSize, string> = {
  none: 'rounded-lg p-0',
  sm: 'rounded-md p-2',
  default: 'rounded-lg p-3',
  lg: 'rounded-xl p-4',
}

/** The gap between the surfaces of a stack, from the spacing scale. */
type FloatingGap = '0' | '0.5' | '1' | '1.5' | '2' | '3' | '4' | '6'

// The gaps follow the spacing scale of Tailwind, so `gap="2"` is `gap-2`.
const gapStyles: Record<FloatingGap, string> = {
  '0': 'gap-0',
  '0.5': 'gap-0.5',
  '1': 'gap-1',
  '1.5': 'gap-1.5',
  '2': 'gap-2',
  '3': 'gap-3',
  '4': 'gap-4',
  '6': 'gap-6',
}

/** How the stack runs: down the page, or across it. */
type FloatingOrientation = 'vertical' | 'horizontal'

// Whether the surface it wraps floats inside a stack: then it flows in the stack, and the stack
// places; the call site passes nothing for this.
const FloatingStackContext = React.createContext(false)

// The width the stack never grows past, so that it fits the area at its own inset.
const maxWidthStyles: Record<FloatingOffset, string> = {
  none: 'max-w-full',
  sm: 'max-w-[calc(100%-1rem)]',
  default: 'max-w-[calc(100%-2rem)]',
  lg: 'max-w-[calc(100%-3rem)]',
}

interface FloatingSurfaceProps extends Omit<
  React.ComponentProps<typeof Surface>,
  'className' | 'color'
> {
  ref?: React.Ref<HTMLDivElement>
  /**
   * Where in the containing area the surface floats; the bottom-right corner when left out.
   * `inline` leaves it in the flow of its parent, which places it, and `offset` then says nothing.
   */
  placement?: FloatingPlacement | 'inline'
  /** How far the surface sits from the edges of its place; the fourth of the scale when left out. */
  offset?: FloatingOffset
  /** The role of the surface: the page, or a popover; the page when left out. */
  variant?: FloatingVariant
  /** The fill of the surface: one of the glass materials, in place of the fill of its role. */
  material?: FloatingMaterial
  /** The padding inside the surface and the rounding of its corners, both growing with the size;
   * the third of the scale when left out. */
  size?: FloatingSize
  /**
   * The meaning of the surface, from the colors of the interface: its border and a tint of its
   * background take the color. It has no color, and a neutral border, when left out.
   */
  color?: Tone | undefined
  className?: string | undefined
}

/**
 * A surface that floats at a corner, or in the middle of the top or bottom edge, of the area that
 * contains it, above the content of that area: it stays where it is while the content scrolls, and
 * it is clipped to the area, so it never covers the rest of the app. It also keeps to the width of
 * the area less its inset, so nothing of it is clipped on a narrow window. The nearest positioned
 * ancestor places it: give the area `relative`. The surface sizes itself to what it holds;
 * anything else, such as its z-index or a wider shape, changes through `className`. Where the
 * parent takes its own size from the surface, such as a box that clips what it holds, give it
 * the `inline` placement: a surface that floats takes no room in its parent.
 */
function FloatingSurface({
  ref,
  placement = 'bottom-right',
  offset = 'default',
  variant = 'default',
  material,
  size = 'default',
  color,
  as = 'div',
  className,
  ...props
}: FloatingSurfaceProps) {
  const inStack = React.useContext(FloatingStackContext)
  // A surface in a stack or inline flows where it is written, so nothing of a place is set on it.
  const place = inStack || placement === 'inline' ? null : placement

  return (
    <Surface
      ref={ref}
      as={as}
      data-slot="floating-surface"
      className={cn(
        'w-fit shrink-0 shadow-lg',
        place !== null && ['absolute z-20', placementStyles[offset][place], maxWidthStyles[offset]],
        material !== undefined ? materialStyles[material] : variantStyles[variant],
        sizeStyles[size],
        color !== undefined && [
          toneClasses[color],
          // The border and a tint of the color of the surface, which the --tone variables give.
          'border-(--tone-border) bg-linear-to-b from-(--tone-soft) to-(--tone-soft)',
        ],
        className,
      )}
      {...props}
    />
  )
}

interface FloatingStackProps extends Omit<React.ComponentProps<'div'>, 'children'> {
  /** Where in the containing area the stack floats; the bottom-right corner when left out. */
  placement?: FloatingPlacement
  /** How far the stack sits from the edges of its place; the fourth of the scale when left out. */
  offset?: FloatingOffset
  /** How the surfaces inside run, down the page or across it; down the page when left out. */
  orientation?: FloatingOrientation
  /** The gap between the surfaces, from the spacing scale; the fourth of the scale when left out. */
  gap?: FloatingGap
  children: React.ReactNode
}

/**
 * A stack of floating surfaces at one place of the containing area: the surfaces inside it flow in
 * it, one after the other by the direction and the gap, keeping their own fill, their size and
 * their shadow; the stack itself has no color of any kind. A surface inside it needs no prop of
 * its own to flow, and a surface outside it floats on its own, as before. The nearest positioned
 * ancestor places the stack: give the area `relative`.
 */
function FloatingStack({
  placement = 'bottom-right',
  offset = 'default',
  orientation = 'vertical',
  gap = '1',
  className,
  children,
  ...props
}: FloatingStackProps) {
  return (
    <FloatingStackContext value={true}>
      <div
        data-slot="floating-stack"
        className={cn(
          'absolute z-20 flex w-fit shrink-0 items-start',
          orientation === 'vertical' ? 'flex-col' : 'flex-row',
          gapStyles[gap],
          placementStyles[offset][placement],
          maxWidthStyles[offset],
          className,
        )}
        {...props}
      >
        {children}
      </div>
    </FloatingStackContext>
  )
}

export {
  type FloatingGap,
  type FloatingMaterial,
  type FloatingOffset,
  type FloatingOrientation,
  type FloatingPlacement,
  type FloatingSize,
  FloatingStack,
  FloatingSurface,
  type FloatingVariant,
}
