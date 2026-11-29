'use client'

import { cn } from 'cn'
import type { CSSProperties } from 'react'

import { toneClasses } from '@/shared/lib/tone'

import { playgroundGround, playgroundTints } from './playground.constants'
import type { PlaygroundTints } from './playground.types'
import { crossLinesOf, rayEndsOf } from './playground-grid.utils'
import { usePlaygroundToneStore } from './playground-tone.store'

interface PlaygroundBackgroundProps {
  /** How strongly each tone colors it in each theme; `playgroundTints` unless given. */
  tints?: PlaygroundTints
  className?: string
}

/**
 * The playground, a wide open space behind a page: a sky, a horizon with a haze of light, and a
 * ground whose grid grows smaller with the distance. It is a still picture, hidden from assistive
 * technology, whose sky, ground and grid take the tone that is asked of it (`usePlaygroundTone`),
 * as strongly as its tints say, turning slowly from one color to the next. It covers the place that
 * holds it, which stacks it behind what it shows; give it `fixed` to cover the whole window.
 */
export function PlaygroundBackground({
  tints = playgroundTints,
  className,
}: PlaygroundBackgroundProps) {
  const tone = usePlaygroundToneStore((state) => state.tone)
  const tint = tone === null ? undefined : tints[tone]
  const tinted = tint === undefined ? null : tone

  return (
    <div
      aria-hidden
      data-slot="playground-background"
      data-tone={tinted ?? undefined}
      className={cn(
        'pointer-events-none absolute inset-0 -z-10 overflow-hidden playground-hue playground-sky',
        tinted !== null && toneClasses[tinted],
        className,
      )}
      style={
        {
          '--playground-strength-light': tint?.light,
          '--playground-strength-dark': tint?.dark,
        } as CSSProperties
      }
    >
      {/* Opaque where it shows, so that a tone keeps its own color, not mixed with the blue of the day. */}
      <div
        data-slot="playground-tint"
        className={cn(
          'absolute inset-0 transition-opacity duration-(--playground-turn) playground-tint',
          tinted === null && 'opacity-0',
        )}
      />
      <PlaygroundGrid />
      <div className="absolute inset-x-0 top-(--playground-horizon) h-48 -translate-y-1/2 playground-haze" />
    </div>
  )
}

/** The grid of the ground under the horizon, drawn in perspective: lines that run to the horizon and across. */
function PlaygroundGrid() {
  const { width, height } = playgroundGround

  return (
    <div className="absolute inset-x-0 top-(--playground-horizon) bottom-0">
      <svg
        viewBox={`0 0 ${String(width)} ${String(height)}`}
        preserveAspectRatio="none"
        className="size-full playground-grid"
      >
        {rayEndsOf().map((end) => (
          <line key={end} x1={width / 2} y1={0} x2={end} y2={height} />
        ))}
        {crossLinesOf().map((line) => (
          <line key={line} x1={0} y1={line} x2={width} y2={line} />
        ))}
      </svg>
    </div>
  )
}
