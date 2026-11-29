/** A cell of the grid of the ground: how far to the side of the middle, and how far back from the near row. */
export interface SceneCell {
  /** Columns from the middle, negative to the left. */
  column: number
  /** Rows from the near edge toward the horizon, from 0. */
  row: number
}

/** The cells an actor may walk in, from the first to the last column and from the near row to the far one. */
export interface WalkArea {
  columns: readonly [number, number]
  rows: readonly [number, number]
}

/**
 * How an actor moves: `wander` walks about its area by itself, `hold` stands where it is, and
 * `home` goes to its home cell and stays.
 */
export type WalkPace = 'wander' | 'hold' | 'home'

/** What an actor is to do on a scene, which what moves it follows. */
export interface WalkPlan {
  /** The id of the actor, one among all the scenes. */
  id: string
  /** Where it stands before it ever walks, and goes back to at the pace `home`. */
  home: SceneCell
  /** Where it may walk. */
  area: WalkArea
  pace: WalkPace
}

/** Where an actor of a scene is, and how long its walk there takes. */
export interface SceneSpot {
  cell: SceneCell
  walkMs: number
}

/** Where a cell shows: its place from the middle of the near row in pixels, the share of its size an actor has there, and what it stands in front of. */
export interface ScenePlace {
  x: number
  y: number
  scale: number
  /** The higher, the nearer to the viewer. */
  order: number
}
