'use client'

import { useEffect, useMemo, useState } from 'react'

import {
  faceCatalog,
  type FacePart,
  type FacePartFamily,
  type FaceTags,
  HumanFace,
  moods,
  spotOf,
} from '@/shared/components/face'

import type { CardEntry } from '../../../design-system.types'
import { SampleCard, SampleGroup, SampleLabel } from '../../Sample'

/** The tags of a variant or a token as lines: one for each kind of tag. */
function TagNotes({ tags }: { tags?: FaceTags | undefined }) {
  const lines = Object.entries(tags ?? {})
  if (lines.length === 0) return <span className="text-muted-foreground">fits every tag</span>
  return (
    <>
      {lines.map(([category, values]) => (
        <span key={category} className="block text-muted-foreground">
          {category}: {values.join(', ')}
        </span>
      ))}
    </>
  )
}

/** One part with every variant of it, drawn on the same person, with its semantic key, the id of its art and its tags. */
function HumanFacePart({ part }: { part: FacePart }) {
  return (
    <SampleCard
      title={`Human face: ${part.key}`}
      description={`${String(part.variants.length)} variants of the ${part.key}${part.optional ? ', which a face may go without' : ''}, each drawn on the same person.`}
    >
      <div className="grid grid-cols-2 gap-x-8 gap-y-10 @xl:grid-cols-3 @3xl:grid-cols-4 @5xl:grid-cols-6">
        {part.variants.map((variant) => (
          <div key={variant.key} className="flex flex-col items-start gap-2">
            <HumanFace
              seed="fay"
              size="2xl"
              spec={{ style: 'plain', parts: { [part.key]: variant.key }, colors: {} }}
            />
            <div className="flex flex-col text-xs">
              <SampleLabel>{variant.key}</SampleLabel>
              <span className="text-muted-foreground">{variant.art}</span>
              <TagNotes tags={variant.tags} />
            </div>
          </div>
        ))}
      </div>
    </SampleCard>
  )
}

/** A card for each part of the catalog. */
const humanFacePartCardEntries: CardEntry[] = faceCatalog.parts.map((part) => ({
  id: `human-face-${part.key}`,
  label: `Human face: ${part.key}`,
  section: 'identity',
  span: 12,
  keywords: `face human ${part.key} variants tags`,
  View: () => <HumanFacePart part={part} />,
}))

/** Every token of every color role as a swatch of its custom property, with its key and tags. */
function HumanFaceTokens() {
  return (
    <SampleCard
      title="Human face: color tokens"
      description="Every token of every color role, as a swatch of its custom property, with its tags."
      className="flex flex-col gap-10"
    >
      {faceCatalog.colors.map(({ role, tokens, fromSeed }) => (
        <SampleGroup
          key={role}
          label={`Color ${role}: ${String(tokens.length)} tokens${fromSeed === true ? ', by the seed' : ''}`}
        >
          <div className="grid grid-cols-2 gap-x-6 gap-y-6 @xl:grid-cols-4 @3xl:grid-cols-6 @5xl:grid-cols-8">
            {tokens.map(({ key, tags }) => (
              <div key={key} className="flex flex-col items-start gap-2">
                <div
                  className="size-10 rounded-full border"
                  style={{ backgroundColor: `var(--human-face-${role}-${key})` }}
                />
                <div className="flex flex-col text-xs">
                  <SampleLabel>{key}</SampleLabel>
                  <span className="text-muted-foreground">
                    --human-face-{role}-{key}
                  </span>
                  <TagNotes tags={tags} />
                </div>
              </div>
            ))}
          </div>
        </SampleGroup>
      ))}
    </SampleCard>
  )
}

/** Every palette: the tokens that go together, and the lip colors that show on its skin. */
function HumanFacePalettes() {
  return (
    <SampleCard
      title="Human face: palettes"
      description={`${String(faceCatalog.palettes.length)} sets of colors that go together: the token of each role, and the lip colors that show on the skin.`}
    >
      <div className="grid grid-cols-1 gap-x-8 gap-y-6 @xl:grid-cols-2 @3xl:grid-cols-3">
        {faceCatalog.palettes.map((palette) => (
          <div key={palette.key} className="flex items-start gap-3">
            <HumanFace
              seed="fay"
              size="xl"
              spec={{ style: 'plain', palette: palette.key, parts: {}, colors: {} }}
            />
            <div className="flex flex-col text-xs">
              <SampleLabel>{palette.key}</SampleLabel>
              <TagNotes tags={palette.tags} />
              {Object.entries(palette.tokens).map(([role, token]) => (
                <span key={role}>
                  <span className="text-muted-foreground">{role} </span>
                  {token}
                </span>
              ))}
              {palette.lips !== undefined && (
                <span>
                  <span className="text-muted-foreground">lips </span>
                  {palette.lips.join(', ')}
                </span>
              )}
            </div>
          </div>
        ))}
      </div>
    </SampleCard>
  )
}

/** The eyes of a face are of a family when they are near in size: each family with its eyes by kind, and then the one face of it going through every mood, so that the eyes change among the family. */
function HumanFaceEyeFamilies() {
  return (
    <SampleCard
      title="Human face: eye families"
      description="Eyes of a size so near that one fades into another. A mood asks the eyes of a face for a round of kinds (open, half, wide, shut, smile), and each eye takes an eye of that kind from the family of the eyes of the face; an eye of no family keeps its own. Each family is shown by kind, then by every change of its first open eye into each of the others, one at a time, and then in every mood. Under each eye is the size of its irises, left and right, or none for an eye that has no iris."
      className="flex flex-col gap-10"
    >
      <SampleGroup label="A change of mood closes the eyes first, and opens them on the new mood; the rounds of steps of a mood change the eyes from one to the next without closing">
        <MoodRound />
      </SampleGroup>
      {faceCatalog.eyeFamilies.map((family) => (
        <EyeFamily key={family.key} family={family} />
      ))}
      <SampleGroup label="Eyes of no family: a mood that changes the kinds of eyes leaves them as they are, and each has a motion of its own - the hearts pulse">
        <div className="flex flex-col items-start gap-2">
          <HumanFace
            seed="fay"
            size="xl"
            spec={{ style: 'plain', parts: { eyes: 'hearts' }, colors: {} }}
          />
          <SampleLabel>hearts</SampleLabel>
        </div>
      </SampleGroup>
    </SampleCard>
  )
}

/** How a face changes its eyes, on one face that never stops: one mood after another, so that the closing and the opening of the change of a mood plays out. */
function MoodRound() {
  const [at, setAt] = useState(0)
  useEffect(() => {
    const timer = setInterval(() => {
      setAt((i) => (i + 1) % moods.length)
    }, 3600)
    return () => {
      clearInterval(timer)
    }
  }, [])
  const mood = moods[at] ?? 'idle'
  return (
    <div className="flex flex-col items-start gap-2">
      <HumanFace seed="eli" size="2xl" mood={mood} />
      <SampleLabel>{mood}</SampleLabel>
    </div>
  )
}

/** The moods that ask something of the eyebrows, resting between each: raised with surprise, drawn together with worry. */
const browMoods = ['idle', 'surprised', 'idle', 'worried'] as const

/** One eyebrow of each family, to watch the same strokes hold with every mood. */
const browVariants = ['thin-arched', 'swept-up', 'thick-flat', 'bushy', 'bold-dots', 'scruffy']

/**
 * How the eyebrows hold with the mood: the moods that ask of them come round on one face - resting,
 * raised with surprise, drawn together with worry - so that the strokes lift and drop where they
 * are; eyebrows of other families round the same way, for the mood moves whatever strokes the face
 * has (see `HumanEyebrows`).
 */
function EyebrowMoodRound({ eyebrows }: { eyebrows?: string }) {
  const [at, setAt] = useState(0)
  useEffect(() => {
    const timer = setInterval(() => {
      setAt((i) => (i + 1) % browMoods.length)
    }, 3000)
    return () => {
      clearInterval(timer)
    }
  }, [])
  const mood = browMoods[at] ?? 'idle'
  return (
    <div className="flex flex-col items-start gap-2">
      <HumanFace
        seed="fay"
        size={eyebrows === undefined ? '2xl' : 'xl'}
        mood={mood}
        {...(eyebrows === undefined
          ? {}
          : { spec: { style: 'plain', parts: { eyebrows }, colors: {} } })}
      />
      <SampleLabel>{eyebrows === undefined ? mood : `${eyebrows} ${mood}`}</SampleLabel>
    </div>
  )
}

/** The members of the families a spec can name as the eyes of a face, in the order of the family: every kind but the smiling ones, which come the other way up and only while the face smiles. */
const roundsOf = faceCatalog.eyeFamilies.map((family) => ({
  key: family.key,
  members: family.members.filter(({ kind }) => kind !== 'smile').map(({ variant }) => variant),
}))

/** How an eye of a family changes into the next one, on one face that goes from member to member: the drawing crosses into the next, the iris of the next settling where the last one was. */
function EyeFamilyRound({ family }: { family: FacePartFamily }) {
  const members = useMemo(
    () => roundsOf.find((round) => round.key === family.key)?.members ?? [],
    [family],
  )
  const [at, setAt] = useState(0)
  useEffect(() => {
    const timer = setInterval(() => {
      setAt((i) => (i + 1) % members.length)
    }, 2100)
    return () => {
      clearInterval(timer)
    }
  }, [members])
  const member = members[at] ?? members[0] ?? ''
  return (
    <div className="flex flex-col items-start gap-2">
      <HumanFace
        seed="fay"
        size="2xl"
        spec={{ style: 'plain', parts: { eyes: member }, colors: {} }}
      />
      <SampleLabel>{member}</SampleLabel>
    </div>
  )
}

/** The size of the irises of a variant of the eyes, left and right, or none for an eye that has no iris (a shut or a smiling one). */
function irisNoteOf(variant: string): string {
  const left = spotOf(variant, 'left')
  const right = spotOf(variant, 'right')
  if (left === null && right === null) return 'no iris'
  return `iris ${String(left?.size ?? '-')}, ${String(right?.size ?? '-')}`
}

/** Every change of an eye of a family, one at a time and over and over: the first open eye of the family and one other member of it take each other's place. The smiling member is left out: it comes the other way up, and only while the face smiles (the happy faces of each family show it). */
function EyeFamilyFlips({ family }: { family: FacePartFamily }) {
  const anchor = family.members.find(({ kind }) => kind === 'open')?.variant ?? ''
  const others = family.members.filter(
    (member) => member.kind !== 'smile' && member.variant !== anchor,
  )
  return (
    <div className="mt-6 grid grid-cols-2 gap-x-6 gap-y-8 @xl:grid-cols-4 @3xl:grid-cols-6 @5xl:grid-cols-8">
      {others.map((member) => (
        <EyeFlip key={member.variant} anchor={anchor} member={member.variant} />
      ))}
    </div>
  )
}

/** Two eyes of a family taking each other's place, over and over: the same change of an eye that a step of a mood makes, alone, so that one change can be watched at a time. */
function EyeFlip({ anchor, member }: { anchor: string; member: string }) {
  const [isSecond, setSecond] = useState(false)
  useEffect(() => {
    const timer = setInterval(() => {
      setSecond((now) => !now)
    }, 2200)
    return () => {
      clearInterval(timer)
    }
  }, [])
  const eyes = isSecond ? member : anchor
  return (
    <div className="flex flex-col items-start gap-2">
      <HumanFace seed="fay" size="xl" spec={{ style: 'plain', parts: { eyes }, colors: {} }} />
      <SampleLabel>{`${anchor} <-> ${member}`}</SampleLabel>
    </div>
  )
}

function EyeFamily({ family }: { family: FacePartFamily }) {
  const first = family.members.find(({ kind }) => kind === 'open')?.variant ?? ''
  const spec = { style: 'plain', parts: { eyes: first }, colors: {} }
  return (
    <SampleGroup label={`Family ${family.key}: ${String(family.members.length)} eyes`}>
      <EyeFamilyRound family={family} />
      <div className="mt-6 grid grid-cols-2 gap-x-6 gap-y-8 @xl:grid-cols-4 @3xl:grid-cols-6 @5xl:grid-cols-8">
        {family.members.map((member) => (
          <div key={`${member.variant}-${member.kind}`} className="flex flex-col items-start gap-2">
            <HumanFace
              seed="fay"
              size="xl"
              spec={{ style: 'plain', parts: { eyes: member.variant }, colors: {} }}
            />
            <div className="flex flex-col text-xs">
              <SampleLabel>{member.variant}</SampleLabel>
              <span className="text-muted-foreground">
                {member.kind}
                {member.isFlipped === true ? ', upside down' : ''} | {irisNoteOf(member.variant)}
              </span>
            </div>
          </div>
        ))}
      </div>
      <EyeFamilyFlips family={family} />
      <div className="mt-6 grid grid-cols-2 gap-x-6 gap-y-8 @xl:grid-cols-4 @3xl:grid-cols-8">
        {moods.map((mood) => (
          <div key={mood} className="flex flex-col items-start gap-2">
            <HumanFace seed="fay" size="xl" spec={spec} mood={mood} />
            <SampleLabel>{mood}</SampleLabel>
          </div>
        ))}
      </div>
    </SampleGroup>
  )
}

/**
 * The families of the mouth and of the eyebrows, for review side by side: what the catalog groups
 * as near each other, each member drawn on the same person with the kind that a mood may ask of it.
 * The mouth is grouped by thickness and by lip (bare lines, mouths with lips, teeth showing, open
 * wide); the eyebrows by length, thickness, curve and tail (thin, straight, thick, short dots,
 * scruffy). Nothing moves here yet: these say what the parts are, the way the eyes began.
 */
function HumanFacePartFamilies() {
  return (
    <SampleCard
      title="Human face: mouth and eyebrow families"
      description="Variants of the mouth and of the eyebrows grouped by how near they look: the mouth by thickness and by lip (bare lines, lips, teeth, open wide), the eyebrows by length, thickness, curve and tail. Each member is drawn on the same person, labeled with the kind a mood may ask for. The mouth takes its kinds from its family as the moods ask: a thinking face presses its lips flat now and then, a waiting one smirks, and speaking runs it through the mouths of its family that sit near each other in size, closed and open and closed again. The eyebrows rise with surprise and draw together with worry, as the strokes of the face's own drawing."
      className="flex flex-col gap-10"
    >
      <SampleGroup label="The eyebrows hold with the mood, the strokes of the face's own drawing: one face through rest, raised with surprise and drawn together with worry, over and over, then the same round on the strokes of each family">
        <EyebrowMoodRound />
        <div className="mt-6 grid grid-cols-2 gap-x-6 gap-y-8 @xl:grid-cols-4 @3xl:grid-cols-6">
          {browVariants.map((eyebrows) => (
            <EyebrowMoodRound key={eyebrows} eyebrows={eyebrows} />
          ))}
        </div>
      </SampleGroup>
      <SampleGroup label="Speaking: the mouth runs through the mouths of its family that sit near each other in place and size, each step it is held placing it a little aside - quicker than a mood moves it, beside its silent self">
        {(
          [
            ['flat-line', true],
            ['flat-line', false],
            ['smirk-lips', true],
            ['clenched-teeth', true],
            ['open-smile', true],
            ['pout', true],
          ] as const
        ).map(([mouth, speaking]) => (
          <div key={`${mouth}-${String(speaking)}`} className="flex flex-col items-start gap-2">
            <HumanFace
              seed="fay"
              size="xl"
              speaking={speaking}
              spec={{ style: 'plain', parts: { mouth }, colors: {} }}
            />
            <SampleLabel>{`${mouth} ${speaking ? 'speaking' : 'silent'}`}</SampleLabel>
          </div>
        ))}
      </SampleGroup>
      {faceCatalog.mouthFamilies.map((family) => (
        <PartFamilyGrid key={family.key} part="mouth" family={family} />
      ))}
      {faceCatalog.eyebrowFamilies.map((family) => (
        <PartFamilyGrid key={family.key} part="eyebrows" family={family} />
      ))}
    </SampleCard>
  )
}

/** One family of a part: every member drawn on the same person, labeled with the kind it is. */
function PartFamilyGrid({ part, family }: { part: string; family: FacePartFamily }) {
  return (
    <SampleGroup label={`Family ${family.key}: ${family.title}`}>
      <div className="grid grid-cols-2 gap-x-6 gap-y-8 @xl:grid-cols-4 @3xl:grid-cols-6 @5xl:grid-cols-8">
        {family.members.map((member) => (
          <div key={`${part}-${member.variant}`} className="flex flex-col items-start gap-2">
            <HumanFace
              seed="fay"
              size="xl"
              spec={{ style: 'plain', parts: { [part]: member.variant }, colors: {} }}
            />
            <div className="flex flex-col text-xs">
              <SampleLabel>{member.variant}</SampleLabel>
              <span className="text-muted-foreground">{member.kind}</span>
            </div>
          </div>
        ))}
      </div>
    </SampleGroup>
  )
}

/** The cards of the catalog of the faces of people: a card for each part, and one for the tokens and one for the palettes. */
export const humanFaceCatalogCardEntries: CardEntry[] = [
  ...humanFacePartCardEntries,
  {
    id: 'human-face-eye-families',
    label: 'Human face: eye families',
    section: 'identity',
    span: 12,
    keywords: 'face human eyes families kinds fade mood',
    View: HumanFaceEyeFamilies,
  },
  {
    id: 'human-face-part-families',
    label: 'Human face: mouth and eyebrow families',
    section: 'identity',
    span: 12,
    keywords: 'face human mouth eyebrows families kinds catalog',
    View: HumanFacePartFamilies,
  },
  {
    id: 'human-face-tokens',
    label: 'Human face: color tokens',
    section: 'identity',
    span: 12,
    keywords: 'face human color tokens semantic roles',
    View: HumanFaceTokens,
  },
  {
    id: 'human-face-palettes',
    label: 'Human face: palettes',
    section: 'identity',
    span: 12,
    keywords: 'face human palettes colors skin hair eyes',
    View: HumanFacePalettes,
  },
]
