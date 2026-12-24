import { mockState } from '../shared/db'
import type { ArtifactOverride, ItemOverride } from './artifacts.types'

// What the mock server changes about artifacts while the app runs: the items and the artifacts that
// a restore or a deletion changed. The fixtures never change.

/** The overrides of the items of the fixtures, by item id. */
export const itemOverrides = mockState<Record<string, ItemOverride>>('item-overrides', () => ({}))
/** The overrides of the artifacts, by artifact id. */
export const artifactOverrides = mockState<Record<string, ArtifactOverride>>(
  'artifact-overrides',
  () => ({}),
)
