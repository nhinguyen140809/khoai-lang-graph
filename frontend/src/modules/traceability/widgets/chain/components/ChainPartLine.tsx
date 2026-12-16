'use client'

import { EdgeLabelRenderer, type EdgeProps } from '@xyflow/react'
import { cn } from 'cn'

import { Edge } from '@/shared/components/ui/edge'
import { smoothEdgePath } from '@/shared/lib/graph'
import { toneClasses } from '@/shared/lib/tone'

import { chainGaps, chainPartLook, itemTraceMessages } from '../item-trace.constants'
import type { ChainFlowPartEdge } from '../item-trace.types'

/**
 * The line from a part to its whole, with its words on it. It is no link, so it opens no menu and
 * nothing chooses it.
 */
export function ChainPartLine({
  id,
  sourceX,
  sourceY,
  targetX,
  targetY,
}: EdgeProps<ChainFlowPartEdge>) {
  const { path, labelX, labelY } = smoothEdgePath(
    { x: sourceX, y: sourceY },
    { x: targetX, y: targetY },
    { endGap: chainGaps.arrow },
  )

  return (
    <>
      <Edge id={id} path={path} {...chainPartLook} arrow />
      <EdgeLabelRenderer>
        <div
          className="rounded-full bg-background"
          style={{
            position: 'absolute',
            transform: `translate(-50%, -50%) translate(${String(labelX)}px, ${String(labelY)}px)`,
          }}
        >
          <span
            className={cn(
              toneClasses[chainPartLook.color],
              'block px-2 py-0.5 text-xs text-muted-foreground',
            )}
          >
            {itemTraceMessages.partOf}
          </span>
        </div>
      </EdgeLabelRenderer>
    </>
  )
}
