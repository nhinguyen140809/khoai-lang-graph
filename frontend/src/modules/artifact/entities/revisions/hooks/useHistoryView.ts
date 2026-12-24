'use client'

import { useReducer } from 'react'

import { applyHistoryViewAction, initialHistoryViewState } from '../history-view.reducer'
import type { HistoryView } from '../revisions.types'

/**
 * The state of the history surface of a record: closed at the start; closing selects the current
 * version again; a new current version is selected and keeps the level, so the surface stays open
 * with the new version on top of the list after a restore.
 */
export function useHistoryView(currentVersion: number): HistoryView {
  const [state, dispatch] = useReducer(
    applyHistoryViewAction,
    initialHistoryViewState(currentVersion),
  )

  // The state is put right during the render that sees a new current version, with nothing else
  // in between.
  if (state.seenCurrentVersion !== currentVersion) {
    dispatch({ type: 'see', currentVersion })
  }

  return {
    level: state.level,
    selectedVersion: state.selectedVersion,
    showsChanges: state.showsChanges,
    open: () => {
      dispatch({ type: 'open' })
    },
    close: () => {
      dispatch({ type: 'close', currentVersion })
    },
    toggleList: () => {
      dispatch({ type: 'toggleList' })
    },
    stepBack: () => {
      dispatch({ type: 'stepBack', currentVersion })
    },
    select: (version: number) => {
      dispatch({ type: 'select', version })
    },
    setShowsChanges: (showsChanges: boolean) => {
      dispatch({ type: 'setShowsChanges', showsChanges })
    },
  }
}
