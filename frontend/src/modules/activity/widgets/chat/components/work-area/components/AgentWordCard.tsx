'use client'

import { cn } from 'cn'

import type { Run } from '@/modules/run/entities'
import type { Message } from '@/modules/thread/entities'
import { useAgentRoleLabels, workflowRefOf } from '@/modules/workflow/entities'
import { AgentFace, FaceName } from '@/shared/components/face'
import { FloatingSurface } from '@/shared/components/ui/floating-surface'
import { Markdown } from '@/shared/components/ui/markdown'
import {
  Message as MessageRow,
  MessageContent,
  MessageHeader,
} from '@/shared/components/ui/message'
import { toneClasses } from '@/shared/lib/tone'
import type { TransientHold } from '@/shared/lib/transient'

import { RefLinks } from '../../entries/RefLinks'

interface AgentWordCardProps {
  /** The run the word was said in, which names the workflow its agent belongs to. */
  run: Run | null
  /** The last word of an agent in the run; none before an agent has spoken. */
  message: Message | null
  /** What holds the island while it is read: the place that shows it passes its own. */
  hold?: TransientHold | undefined
  /** Closes the island at once, by the Escape key. */
  onEscape?: (() => void) | undefined
}

/**
 * The last word of an agent, held in an island of its own: it shows as the entry of the chat it
 * comes from, with the face and the name of its agent, its Markdown and the documents it names.
 * The place that shows it says how long it stays and what holds it.
 */
export function AgentWordCard({ run, message, hold, onEscape }: AgentWordCardProps) {
  const roleLabels = useAgentRoleLabels(workflowRefOf(run))

  if (message === null) return null
  const roleLabel =
    message.agent_role === null ? null : (roleLabels.get(message.agent_role) ?? message.agent_role)

  return (
    <FloatingSurface
      placement="inline"
      material="glass"
      role="status"
      className="w-full"
      onKeyDown={(event) => {
        if (event.key === 'Escape') onEscape?.()
      }}
      {...hold}
    >
      <MessageRow align="start">
        <MessageContent className="gap-2">
          {roleLabel !== null && (
            <MessageHeader
              className={cn(
                'items-center gap-1.5 px-0 text-(--tone-strong)',
                toneClasses.secondary,
              )}
            >
              {message.agent_role !== null && <AgentFace seed={message.agent_role} size="sm" />}
              {message.agent_role === null ? (
                roleLabel
              ) : (
                <FaceName seed={message.agent_role} className="text-sm font-semibold">
                  {roleLabel}
                </FaceName>
              )}
            </MessageHeader>
          )}
          {/* A word that runs long keeps the island within the window: what is over it waits
              under the pointer, which holds the island while it is read. */}
          <div className="max-h-72 overflow-y-auto text-sm leading-6">
            <Markdown>{message.content}</Markdown>
            <RefLinks message={message} />
          </div>
        </MessageContent>
      </MessageRow>
    </FloatingSurface>
  )
}
