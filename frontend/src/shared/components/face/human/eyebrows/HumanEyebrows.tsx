'use client'

import { type CSSProperties, type ReactNode, useMemo } from 'react'

import { renderMarkup } from '@/shared/lib/markup'

import type { BrowRole } from '../human-face.types'
import { paintTokens } from '../markup/markup.utils'
import { humanBrowStates } from './eyebrow.constants'
import { eyebrowLayer } from './eyebrow.utils'

/** One drawing of the eyebrows, as elements painted with the tokens of the face. */
function drawnBrows(art: string, tokens: Readonly<Record<string, string>>): ReactNode {
  return renderMarkup(paintTokens(eyebrowLayer(art), tokens))
}

/**
 * One drawing of the eyebrows, from the art of the eyebrows: the strokes of the face's own brows,
 * which the mood moves as they are - raised with surprise, drawn together with worry - where it
 * holds them said by the data (see `humanBrowStates`), the rule `human-face-brows` in the style
 * sheet only rendering it, never another drawing. `place` is the place that the art gives the
 * eyebrows in the face.
 */
export function HumanEyebrows({
  role,
  art,
  place,
  tokens,
}: {
  role: BrowRole
  art: string
  place: string | undefined
  tokens: Readonly<Record<string, string>>
}) {
  const picture = useMemo(() => drawnBrows(art, tokens), [art, tokens])
  const holds = humanBrowStates[role]
  return (
    <g transform={place} data-brows={role}>
      <g
        className="human-face-brows"
        style={
          {
            '--brows-dy': `${String(holds.dy)}px`,
            '--brows-sx': String(holds.sx),
          } as CSSProperties
        }
      >
        {picture}
      </g>
    </g>
  )
}
