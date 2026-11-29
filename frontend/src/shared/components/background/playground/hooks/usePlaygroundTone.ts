'use client'

import { useEffect } from 'react'

import type { Tone } from '@/shared/lib/tone'

import { usePlaygroundToneStore } from '../playground-tone.store'

/**
 * Colors the sky and the ground of the playground behind the caller in a tone, for as long as the
 * caller shows; none leaves the playground in its own colors.
 */
export function usePlaygroundTone(tone: Tone | null) {
  useEffect(() => {
    usePlaygroundToneStore.setState({ tone })
    return () => {
      usePlaygroundToneStore.setState({ tone: null })
    }
  }, [tone])
}
