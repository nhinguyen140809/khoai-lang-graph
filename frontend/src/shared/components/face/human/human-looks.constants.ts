import type { FaceLooks } from '../face.types'
import type { EyeStep, HumanMoodLook, MouthStep } from './human-face.types'

/** How long a step of the eyes lasts when the eyes have only one, so that they stay as they are: an hour. */
const restMs = 3_600_000

/** The rounds of steps of the eyes of the moods that go the same for both eyes. */
const idleEyes: readonly EyeStep[] = [{ role: 'rest', ms: restMs }]

const thinkingEyes: readonly EyeStep[] = [
  { role: 'rest', ms: 1800 },
  { role: 'open', ms: 1900, look: 'up' },
  { role: 'rest', ms: 1300, look: 'up' },
  { role: 'open', ms: 1700, look: 'down' },
  { role: 'rest', ms: 1200, look: 'down' },
]

const workingEyes: readonly EyeStep[] = [
  { role: 'rest', ms: 2400 },
  { role: 'open', ms: 1800 },
]

const waitingEyes: readonly EyeStep[] = [
  { role: 'rest', ms: 3200 },
  { role: 'open', ms: 1400 },
]

const worriedEyes: readonly EyeStep[] = [
  { role: 'wide', ms: 2800 },
  { role: 'rest', ms: 1400 },
]

const surprisedEyes: readonly EyeStep[] = [{ role: 'wide', ms: restMs }]

const sleepingEyes: readonly EyeStep[] = [{ role: 'shut', ms: restMs }]

/** What each mood does to the face of a person: where the eyes look, how the head and the body
 * move, what the eyes go through and what the mouth does. The head sways while it thinks
 * and works, tilts when worried; the body breathes at rest. A sleeping mouth droops, like
 * a worried one but shut eyed. The eyes go through a round of looks and so does the mouth, each a kind of its part
 * from the family of the part (see `eyeShapeOf` and `mouthShapeOf`), timed as one where the face
 * moves as a whole: a face that thinks presses its lips flat now and then, a working one holds
 * them flat, a waiting one smirks. The other states take the look of their mood.
 */
const idleMouth: readonly MouthStep[] = [{ role: 'rest', ms: restMs }]
const thinkingMouth: readonly MouthStep[] = [
  { role: 'rest', ms: 1800 },
  { role: 'flat', ms: 1900 },
  { role: 'rest', ms: 1300 },
  { role: 'flat', ms: 1700 },
]
const workingMouth: readonly MouthStep[] = [
  { role: 'rest', ms: 2400 },
  { role: 'flat', ms: 1800 },
]
const waitingMouth: readonly MouthStep[] = [
  { role: 'rest', ms: 3200 },
  { role: 'smirk', ms: 1400 },
]

export const humanLooks: FaceLooks<HumanMoodLook> = {
  idle: {
    gaze: 'drift',
    body: 'breathe',
    eyes: { left: idleEyes, right: idleEyes },
    mouth: idleMouth,
  },
  thinking: {
    gaze: 'ponder',
    pose: 'sway',
    eyes: { left: thinkingEyes, right: thinkingEyes },
    mouth: thinkingMouth,
  },
  working: {
    gaze: 'scan',
    pose: 'sway',
    eyes: { left: workingEyes, right: workingEyes },
    mouth: workingMouth,
  },
  waiting: {
    gaze: 'glance',
    eyes: { left: waitingEyes, right: waitingEyes },
    mouth: waitingMouth,
  },
  happy: {
    gaze: 'still',
    eyes: {
      left: [
        { role: 'smile', ms: 4200 },
        { role: 'rest', ms: 1400 },
      ],
      right: [
        { role: 'smile', ms: 3000 },
        { role: 'shut', ms: 450 },
        { role: 'smile', ms: 750 },
        { role: 'rest', ms: 1400 },
      ],
    },
    mouth: [{ role: 'smile', ms: restMs }],
  },
  worried: {
    gaze: 'down',
    pose: 'tilt',
    eyes: { left: worriedEyes, right: worriedEyes },
    mouth: [{ role: 'frown', ms: restMs }],
    eyebrows: 'furrowed',
  },
  surprised: {
    gaze: 'still',
    eyes: { left: surprisedEyes, right: surprisedEyes },
    mouth: [{ role: 'open', ms: restMs }],
    eyebrows: 'raised',
  },
  sleeping: {
    gaze: 'still',
    eyes: { left: sleepingEyes, right: sleepingEyes },
    mouth: [{ role: 'frown', ms: restMs }],
    isEyesShut: true,
  },
}
