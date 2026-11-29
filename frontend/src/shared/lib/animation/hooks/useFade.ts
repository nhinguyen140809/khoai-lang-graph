'use client'

import { useState } from 'react'

/**
 * What fades into what: the drawing to show and the one it replaces, kept while what is shown
 * changes, so that one can fade into the other. `to` is what shows now; `from` is what it
 * replaces, none until what is shown has changed once. `keyOf` tells one shown thing from
 * another, so that what is given again, drawn the same, does not count as a change; it is the
 * thing itself by default, so what is given must be one thing while it shows (held in a memo, or
 * a primitive).
 */
export function useFade<Shown>(
  target: Shown,
  keyOf: (shown: Shown) => unknown = (shown) => shown,
): { from: Shown | null; to: Shown } {
  const [shown, setShown] = useState<{ from: Shown | null; to: Shown }>({
    from: null,
    to: target,
  })
  if (keyOf(shown.to) !== keyOf(target)) setShown({ from: shown.to, to: target })
  return shown
}
