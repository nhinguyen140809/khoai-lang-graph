'use client'

import { useEffect, useEffectEvent } from 'react'
import { toast } from 'sonner'

import { actionToastDuration } from '@/shared/components/ui/sonner'

import { activityChatMessages } from '../../../activity-chat.constants'
import { workAreaMessages } from '../work-area.constants'

/**
 * Says in a toast that the activity could not be loaded, with Try again, each time a load fails:
 * a toast lies over everything, such as a review that covers the place of the error, and blocks
 * nothing. It leaves when the load is tried again, and with the caller.
 */
export function useLoadFailureToast({
  id,
  isFailed,
  retry,
}: {
  /** The id of the toast, one for each place that loads. */
  id: string
  isFailed: boolean
  retry: () => void
}) {
  const retryNow = useEffectEvent(retry)

  useEffect(() => {
    if (!isFailed) return
    toast.error(activityChatMessages.loadError, {
      id,
      duration: actionToastDuration,
      action: {
        label: workAreaMessages.retry,
        onClick: () => {
          retryNow()
        },
      },
    })
    return () => {
      toast.dismiss(id)
    }
  }, [id, isFailed])
}
