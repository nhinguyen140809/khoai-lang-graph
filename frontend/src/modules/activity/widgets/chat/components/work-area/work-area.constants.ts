/** The words of the work area of the chat of a project in the user view. */
export const workAreaMessages = {
  /** Names the stack of the status of the run and of the agents, for assistive technology. */
  stack: 'Work',
  /** Names the rail of the agents, for assistive technology. */
  rail: 'Agents',
  /** Names the card of the status of the run, which a focus opens, for assistive technology. */
  status: 'Run status',
  /** Names the bar of the stages of the run, for assistive technology. */
  progress: 'Progress',
  /** The button under the prompt that opens the playground. */
  openPlayground: 'Open playground',
  /** The button under the prompt that comes back to the chat. */
  openChat: 'Open chat',
  /** The model field of the menu of an agent. */
  model: 'Model',
  /** The effort field of the menu of an agent. */
  effort: 'Effort',
  /** The model of an agent that the server picks when the user has not chosen one. */
  serverDefault: 'Server default',
  /** The effort of an agent that the model decides when the user has not chosen one. */
  effortDefault: 'Default',
  /** The model field while the models load, and when they cannot. */
  modelsLoading: 'Loading',
  modelsUnavailable: 'Unavailable',
  modelsError: 'The models could not be loaded.',
  retry: 'Try again',
} as const

/** The efforts an agent may work with, as the user reads them; illustrative until the server takes them. */
export const workEfforts = ['low', 'medium', 'high'] as const

/** The label of each effort of an agent. */
export const workEffortLabels: Record<(typeof workEfforts)[number], string> = {
  low: 'Low',
  medium: 'Medium',
  high: 'High',
}

/** The id of the button under the prompt, which the island of the chat grows out of and goes back into. */
export const openWorkButtonId = 'open-work-button'

/** How long the rail waits before the menu of an agent opens on a pointer over it. */
export const agentMenuOpenMs = 300

/**
 * How long the menu of an agent stays after the pointer has left where it was, so that a pointer
 * aimed at it reaches it while it is still open: the hand crosses from the face to the menu, and
 * on from an entry into the menu that the entry opens beside it.
 */
export const agentMenuCloseMs = 300

/** The room the floating prompt keeps at the foot of the window, which the rail of the agents leaves empty, in pixels. */
export const railPromptRoom = 96

/** The smallest share of its length the rail of the agents shrinks to; past it the rail scrolls. */
export const railLeastScale = 0.6

/** The least height the rail of the agents shows in, however low the window is, in pixels: one face and its room. */
export const railLeastRoom = 56

/** The height the stage of the playground draws its actors whole in, in pixels; a lower one draws them smaller. */
export const stageHeight = 450

/** The smallest share of their size the actors of the stage are drawn at. */
export const stageLeastScale = 0.5

/** How many columns to each side of the middle the actors of the stage walk, where it is wide enough. */
export const stageColumns = 3

/** How many columns to each side the actors walk while they talk, close enough to be talking. */
export const stageTalkColumns = 2

/** The rows the actors of the stage walk, from the near edge toward the horizon. */
export const stageRows = [0, 2] as const
