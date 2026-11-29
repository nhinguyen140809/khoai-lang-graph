import {
  playgroundDepths,
  playgroundDepthStep,
  playgroundGround,
  playgroundRayGap,
  playgroundRaysPerSide,
} from './playground.constants'

/**
 * Where each line that runs to the horizon meets the near edge of the ground. They all start from
 * the middle of the horizon, so they close in on one another with the distance.
 */
export function rayEndsOf(): number[] {
  const middle = playgroundGround.width / 2
  return Array.from(
    { length: playgroundRaysPerSide * 2 + 1 },
    (_, index) => middle + (index - playgroundRaysPerSide) * playgroundRayGap,
  )
}

/**
 * How far below the horizon each line that runs across the ground lies, from the near edge up. The
 * lines are evenly apart on the ground, so on the screen they crowd toward the horizon, as what is
 * seen at a distance does.
 */
export function crossLinesOf(): number[] {
  return Array.from(
    { length: playgroundDepths },
    (_, index) => playgroundGround.height / (1 + index * playgroundDepthStep),
  )
}
