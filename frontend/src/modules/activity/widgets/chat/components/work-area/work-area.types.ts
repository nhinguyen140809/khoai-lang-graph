import type { LatestStepNote } from '@/modules/activity/entities'
import type { ModelCatalogEntry } from '@/modules/llm-model/entities'
import type { Message } from '@/modules/thread/entities'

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

/**
 * What the place over the prompt says of the run: the last word of an agent, or the latest note
 * of its work, whichever was said later.
 */
export type WorkNewsItem =
  { kind: 'word'; message: Message } | { kind: 'note'; note: LatestStepNote }
