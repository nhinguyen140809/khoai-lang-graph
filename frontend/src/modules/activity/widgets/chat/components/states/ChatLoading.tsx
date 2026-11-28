import { PageColumn } from '@/shared/components/frame'
import { LoadingState } from '@/shared/components/state'

import { activityChatMessages } from '../../activity-chat.constants'

/** The lines that stand for the chat while it loads. */
export function ChatLoading() {
  return (
    <PageColumn width="chat" isFlush>
      <LoadingState
        label={activityChatMessages.loading}
        layout="lines"
        alternate
        rows={6}
        gap={4}
        itemHeight={10}
      />
    </PageColumn>
  )
}
