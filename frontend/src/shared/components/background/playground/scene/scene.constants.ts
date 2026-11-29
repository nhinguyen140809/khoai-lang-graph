/** The width of a cell of the near row, in pixels. */
export const sceneColumnWidth = 128

/** How far over the feet of an actor of the near row the horizon lies, in pixels: what a farther row climbs toward. */
export const sceneHorizonRise = 160

/** The farthest an actor walks at one go, in columns and in rows. */
export const sceneStride = { columns: 2, rows: 1 } as const

/** How long a walk takes for each column and each row that it crosses, in milliseconds. */
export const sceneWalkMs = { column: 900, row: 700 } as const

/** How long an actor stands between two walks, from the shortest to the longest, in milliseconds. */
export const sceneRestMs = { least: 2500, most: 6000 } as const

/** How long an actor that has just come stands before its first walk, in milliseconds. */
export const sceneArrivalMs = 8000

/** The widths of an actor and of its figure, in pixels, which what places the actors keeps apart by. */
export const sceneActorSize = { width: 208, figure: 160 } as const
