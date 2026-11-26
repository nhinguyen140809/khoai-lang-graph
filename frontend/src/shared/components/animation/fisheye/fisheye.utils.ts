/**
 * The scale of one item of a fisheye at a distance from the focus of the pointer: the full growth
 * at the focus itself, none at the range, and a cosine between, so the items rise and fall as one
 * wave, the way the dock of macOS magnifies its icons.
 */
export function fisheyeScale(distance: number, range: number, growth: number): number {
  if (range <= 0 || distance >= range) return 1
  return 1 + (growth * (Math.cos((distance / range) * Math.PI) + 1)) / 2
}
