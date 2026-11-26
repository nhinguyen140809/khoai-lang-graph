/** The words of the work area of the chat of a project in the user view. */
export const workAreaMessages = {
  /** Names the stack of the status of the run and of the agents, for assistive technology. */
  stack: 'Work',
  /** Names the rail of the agents, for assistive technology. */
  rail: 'Agents',
  /** Names the bar of the stages of the run, for assistive technology. */
  progress: 'Progress',
  /** The button under the prompt that opens the playground. */
  openPlayground: 'Open playground',
  /** The button under the prompt that comes back to the chat. */
  openChat: 'Open chat',
  /** The words of the card of an agent: what takes its choices, and what drops them. */
  apply: 'Apply',
  clear: 'Clear',
  /** The model field of the card of an agent. */
  model: 'Model',
  /** The effort field of the card of an agent. */
  effort: 'Effort',
  /** The model of an agent that the server picks when the user has not chosen one. */
  serverDefault: 'Server default',
  /** Names the stage the agent works in, under its name in its card. */
  worksIn: (stage: string) => `Works in ${stage}`,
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

/** How long the rail waits before the card of an agent opens on a pointer over it. */
export const agentCardOpenMs = 300

/** How long the card of an agent stays after the pointer has left it, so that a pointer aimed at it keeps it open. */
export const agentCardCloseMs = 150
