import type { LatestStepNote } from '@/modules/activity/entities'
import type { ModelCatalogEntry } from '@/modules/llm-model/entities'
import type { SceneCell, WalkArea } from '@/shared/components/background'
import type { FaceSpec, Mood } from '@/shared/components/face'

/** One agent of a workflow, as the rail of the work area shows it. */
export interface WorkAgent {
  /** The role of the agent, which its face and the model it runs on are chosen by. */
  role: string
  /** The name of the agent as the user reads it, from the workflow it belongs to. */
  label: string
  /** The key of the stage the agent works in. */
  stage: string
  /** The title of that stage, as the user reads it. */
  stageTitle: string
}

/**
 * The model of an agent as its menu shows it: the models are loading, they could not be loaded, or
 * they are there, with the one chosen for the role (null for the model of the server), its name,
 * and those the role may take.
 */
export type AgentModelChoice =
  | { state: 'pending' }
  | { state: 'error'; retry: () => void }
  | {
      state: 'success'
      chosenId: string | null
      chosenName: string | null
      options: readonly ModelCatalogEntry[]
      choose: (modelId: string | null) => void
    }

/** How the rail of the agents fits the window. */
export interface RailFit {
  /** The share of its size the rail is drawn at, from its least share to all of it (1). */
  scale: number
  /** The height the rail scrolls past, before it is shrunk; null while it fits without scrolling. */
  maxLength: number | null
}

/** The agents of the workflows of the project, each as one rail item: the requirements workflow first, the one that answers a message about the app after. */
export interface WorkAgents {
  main: readonly WorkAgent[]
  assistance: readonly WorkAgent[]
}

/** The persona that the agent at work talks with, as it stands on the stage of the playground. */
export interface StageGuest {
  /** What its face draws from when its spec names nothing. */
  seed: string
  name: string
  /** The face chosen for it; null when its item names none. */
  spec: FaceSpec | null
}

/** What the stage of the playground shows of the work of the run. */
export interface StageView {
  /** The mood of the agent on the stage. */
  mood: Mood
  /** The acts drawn around the agent while the run works; none otherwise. */
  acts: readonly string[]
  /** The latest note of the phase at work, which the agent says; null without one. */
  note: LatestStepNote | null
  /** What the agent says while the work waits for the user or has failed; none otherwise. */
  line: string | undefined
  /** The title of the stage of the work, else the status of the run, under the stage; none without a run. */
  caption: string | undefined
  /** The item that the phase at work is about, such as the persona that is interviewed. */
  subjectItemId: string | undefined
}

/** How far the work area knows who is at work: not yet, never since a load failed, or it does. */
export type StageLoad = 'pending' | 'error' | 'ready'

/** The side of an actor on the stage that what it says stands at. */
export type BubbleSide = 'left' | 'right'

/** Where one actor of the stage walks, and where it stands at home. */
export interface StagePart {
  home: SceneCell
  area: WalkArea
}
