'use client'

import { RestoreVersionDialog, useRestoreVersionDialog } from '@/modules/artifact/features/restore'
import { useReloadTraces } from '@/modules/trace/entities'

/**
 * The dialogs of the restores of the documents, which the history surface opens through its
 * store. The layout of a project mounts it once,
 * after ProjectDialogs, so that the screen has one of each, whatever opens it. A restore reloads
 * the traces, so the widget sits in `documents`.
 */
export function DocumentDialogs() {
  const restore = useRestoreVersionDialog()
  const reloadTraces = useReloadTraces()

  return (
    <>
      {restore.targetId !== null && (
        <RestoreVersionDialog
          key={restore.targetId}
          revisionKey={restore.targetId}
          open={restore.open}
          onOpenChange={restore.setOpen}
          onClosed={restore.closed}
          onChanged={reloadTraces}
        />
      )}
    </>
  )
}
