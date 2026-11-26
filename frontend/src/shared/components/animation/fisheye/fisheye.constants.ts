/** How far from the pointer an item of a fisheye still grows: past the two neighbours of the one under it. */
export const fisheyeRangePx = 96

/** How much an item grows under the pointer itself, as a share of its size: enough to see, small enough to stay inside its rail. */
export const fisheyeGrowth = 0.3

/** How long the pointer may rest on the rail before the wave settles and only the held item stays. */
export const fisheyeRestMs = 300
