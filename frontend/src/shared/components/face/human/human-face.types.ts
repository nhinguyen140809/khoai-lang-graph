import type { FaceProps, MotionLook } from '../face.types'

/** The tags of a variant: for each category of tags, the values that fit it. */
export type FaceTags = Readonly<Record<string, readonly string[]>>

/** One drawing of a part of a face, as the catalog names it. */
export interface FaceVariant {
  /** The id of the variant, in words: what the catalog, a face spec and the mood table name. */
  key: string
  /** The id of its drawing in the art. */
  art: string
  title: string
  tags: FaceTags
}

/** A part of a face (hair, eyes, mouth, ...) with every drawing of it. */
export interface FacePart {
  key: string
  style: string
  /** A face may have none of it. */
  optional: boolean
  variants: readonly FaceVariant[]
}

/** The tones that a color role may take, by name: a token has no value, the style sheet holds it. */
export interface FaceColorRole {
  role: string
  /** A face that names no token for the role takes one by its seed, in place of the one of the palette (a background, which a palette does not name). */
  fromSeed?: boolean
  tokens: readonly { key: string; title: string; tags?: FaceTags }[]
}

/** A named pick of one token for every role, that go well together (a skin and the eyes and the hair that it is usually seen with). */
export interface FacePalette {
  key: string
  title: string
  /** The tags that the whole set fits: no token of it fits less. */
  tags: FaceTags
  /** A face that names no palette may take this one by its seed (the natural ones). */
  fromSeed?: boolean
  /** Lip colors that show on the skin of the palette, which a face that may wear a lip color takes one of (its own mouth is a dark tone). */
  lips?: readonly string[]
  tokens: Readonly<Record<string, string>>
}

/** One of the motions that an eye may have of its own, whatever its family asks of it (see `soloEyeMotions`): a heart swells, a thick set of lashes flutters. */
export type SoloEyeMotion = 'pulse' | 'flutter'

/** One variant of a family of a part of a face: the variant, the kind it is (for the eyes `open`, `half`, `wide`, `shut`, `smile`; for the mouth `smile`, `smirk`, `frown`, `flat`, `open`; for the eyebrows `rest`, `raised`, `furrowed`), and whether it is drawn upside down (a bowl of a shut eye as the arch of a smile). */
export interface FacePartMember {
  variant: string
  kind: string
  isFlipped?: boolean
}

/** Variants of one part that look near each other (see the families of the eyes, of the mouth and of the eyebrows in the catalog): a face whose part is one of them takes its other kinds from the family, so that what changes stays in character. A part of no family keeps the one it has. */
export interface FacePartFamily {
  key: string
  title: string
  members: readonly FacePartMember[]
}

/** Every part, color and tag of the faces of people, as its catalog lists them. */
export interface FaceCatalog {
  description: string
  styles: readonly { key: string; title: string; package: string; license: string }[]
  tagCategories: readonly { key: string; values: readonly string[] }[]
  parts: readonly FacePart[]
  colors: readonly FaceColorRole[]
  palettes: readonly FacePalette[]
  /** The kinds that an eye of a family may be. */
  eyeKinds: readonly string[]
  eyeFamilies: readonly FacePartFamily[]
  /** The kinds a mouth of a family may be asked for: the mouth the face has (`rest`), smiling, smirking, frowning, a flat line, or an open one. */
  mouthKinds: readonly string[]
  mouthFamilies: readonly FacePartFamily[]
  /** The kinds eyebrows of a family may be asked for: as the face has them (`rest`), raised, or furrowed. */
  eyebrowKinds: readonly string[]
  eyebrowFamilies: readonly FacePartFamily[]
}

/**
 * The face of a user as the user, or an agent for them, has chosen it: a variant of some of the
 * parts and a token for some of the roles. What it does not name comes from the seed (a part) or
 * from the palette of the plain look (a color).
 */
export interface FaceSpec {
  style: string
  /** The palette that the colors come from, by key: the colors that go together. The seed picks one where there is none. */
  palette?: string
  /** The variant of a part by key; `null` for a part that a face may go without, to say that it has none. */
  parts: Readonly<Record<string, string | null>>
  colors: Readonly<Record<string, string>>
}

/** The frame that a face is drawn in: a circle with the pastel background of the face, or none (the head only, with no background and no clipping). */
export type HumanFrame = 'circle' | 'none'

/** What the face of a person is given: what every face is given, the spec that says what it looks like, and the frame it is drawn in. */
export interface HumanFaceProps extends FaceProps {
  /** The frame of the face; a circle by default. */
  frame?: HumanFrame
  /** What the face looks like, where it is chosen; a part or a color that it does not name comes from the seed. */
  spec?: FaceSpec | null
  /** The mouth opens and closes as if speaking, whatever the mood asks of it (see `HumanMouth`). */
  speaking?: boolean
  /** The face is mirrored, to look the other way, with all that moves it. */
  isFlipped?: boolean
}

/** How an eye is asked to look: as the face has it (`rest`), or as a kind of eye of its family. */
export type EyeRole = 'rest' | 'open' | 'half' | 'wide' | 'shut' | 'smile'

/** What an eye is asked to look like, and for how long, in milliseconds. */
export interface EyeStep {
  role: EyeRole
  ms: number
  /** The eye looks up or down in its lid for the step: the iris moves there, the eye stays. */
  look?: EyeLook
}

/** Which way an eye looks in its lid for a step, besides where the gaze of the face takes it. */
export type EyeLook = 'up' | 'down'

/** What a mood asks of each eye: a round of steps, which comes round again after the last. The eyes of a face go each its own way. */
export interface HumanEyesLook {
  left: readonly EyeStep[]
  right: readonly EyeStep[]
}

/** An eye as it is drawn: the variant of the art, and whether it is upside down. */
export interface EyeShape {
  variant: string
  isFlipped: boolean
  /** The way it looks in its lid; none when it looks as the gaze does. It does not make another drawing. */
  look: EyeLook | null
}

/** What is asked of one drawing of an eye (see `eyeLayer`). */
export interface EyeLayerOptions {
  /** The drawing is upside down. */
  isFlipped: boolean
  /** The drawing has its iris: not where the iris of another eye stays in its place while the lids change. */
  hasIris: boolean
  /** Where the iris settles into its place, the middle that it grows and moves about, when it comes from another eye. */
  settleAt?: { x: number; y: number }
}

/** How the mouth is asked to look: as the face has it (`rest`), or as a kind of mouth of its family. */
export type MouthRole = 'rest' | 'smile' | 'smirk' | 'frown' | 'flat' | 'open'

/** What a mood asks of the mouth: how it is asked to look, and for how long, in milliseconds. */
export interface MouthStep {
  role: MouthRole
  ms: number
}

/** One step of speaking: a mouth to show - the one the face has (`rest`) or one named by its key - the place aside from its own that it sits at, and for how long, in milliseconds. */
export interface SpeakingStep {
  /** The mouth by the key the catalog gives it, or `rest` for the one the face itself has. */
  mouth: string
  /** How far aside the mouth sits for this step, in the units of the mouth part; none for its own place. */
  x?: number
  y?: number
  ms: number
}

/** How the eyebrows are asked to look: as the face has them (`rest`), raised, or drawn together. */
export type BrowRole = 'rest' | 'raised' | 'furrowed'

/** What a mood does to the face of a person: how it moves, what the eyes and the mouth go through, and how the eyebrows hold. */
export interface HumanMoodLook extends MotionLook {
  eyes: HumanEyesLook
  /** The round of steps the mouth goes through, which comes round again after the last. */
  mouth: readonly MouthStep[]
  /** How the eyebrows hold for the mood; resting when it is not given. */
  eyebrows?: BrowRole
  /** The eyes are shut for the whole of the mood, such as in sleep, so that they do not blink; open when it is not given. */
  isEyesShut?: boolean
}

/** Where an iris is and how large: the middle, and the side of a square of the same area. */
export interface IrisSpot {
  x: number
  y: number
  size: number
}

/** One drawing of a pair of eyes: the shapes of the white of the eye, the gleam in the iris, the iris and the lid, as paths of the eye part of the art, or nothing for a shape that the eyes do not have. */
export interface HumanEyeArt {
  /** Where the iris of each eye is, as the middle and the size (the side of a square of its area), in the units of the eye part; none for an eye that has no iris. */
  spots: { left: IrisSpot | null; right: IrisSpot | null }
  white: string
  shine: string
  /** The shape that cuts the iris where it moves over the white of the eye, or nothing for an eye with no white. */
  socket: string
  iris: string
  lid: string
}
