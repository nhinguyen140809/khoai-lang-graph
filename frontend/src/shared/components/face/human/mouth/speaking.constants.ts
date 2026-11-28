import type { SpeakingStep } from '../human-face.types'

/**
 * The rounds of steps that the mouth goes through while the face speaks, one for each family of
 * the mouth: each step names the mouth it shows - the one the face itself has (`rest`) or one of
 * its family, all sitting near each other in place and size - and the place it sits at while it
 * shows it, a little aside from its own for a mouth that is held, so that the mouth moves as it
 * talks and not only through its shapes: the fade of one step into the next closes it where it
 * was and opens it where it lands. Speech is mostly open, at least six times as much of it as
 * of the closings (a mouth that bares its teeth is not an open one), and the mouths that sit
 * apart from the rest are left out (the flat line rides high, the tiny line sits low below). A
 * family that no round names keeps to the steps of its mood.
 */
export const humanSpeakingMouths: Readonly<Record<string, readonly SpeakingStep[]>> = {
  line: [
    { mouth: 'open-oh', x: 4, y: 2, ms: 420 },
    { mouth: 'open-oh', x: -2, y: 4, ms: 420 },
    { mouth: 'open-oh', x: 2, y: -4, ms: 420 },
    { mouth: 'droplet', ms: 420 },
    { mouth: 'droplet', x: 4, y: 2, ms: 420 },
    { mouth: 'rest', ms: 140 },
    { mouth: 'squiggle', x: -2, y: 4, ms: 420 },
    { mouth: 'squiggle', x: 2, y: -4, ms: 420 },
    { mouth: 'wry', ms: 140 },
  ],
  lips: [
    { mouth: 'open-oh', x: 4, y: 2, ms: 480 },
    { mouth: 'open-oh', x: -2, y: 4, ms: 480 },
    { mouth: 'lips-side', ms: 140 },
    { mouth: 'open-oh', x: 2, y: -4, ms: 480 },
    { mouth: 'open-oh', x: 4, y: 2, ms: 480 },
    { mouth: 'rest', ms: 140 },
  ],
  teeth: [
    { mouth: 'open-oh', x: 4, y: 2, ms: 420 },
    { mouth: 'open-oh', x: -2, y: 4, ms: 420 },
    { mouth: 'droplet', ms: 420 },
    { mouth: 'droplet', x: 2, y: -4, ms: 420 },
    { mouth: 'toothy-grin', ms: 130 },
    { mouth: 'open-oh', x: 4, y: 2, ms: 420 },
    { mouth: 'open-oh', x: -2, y: 4, ms: 420 },
    { mouth: 'clenched-teeth', ms: 130 },
  ],
  open: [
    { mouth: 'open-oh', x: 4, y: 2, ms: 420 },
    { mouth: 'open-oh', x: -2, y: 4, ms: 420 },
    { mouth: 'droplet', ms: 420 },
    { mouth: 'droplet', x: 2, y: -4, ms: 420 },
    { mouth: 'small-open', ms: 420 },
    { mouth: 'small-open', x: 4, y: 2, ms: 420 },
    { mouth: 'rest', ms: 140 },
  ],
}
