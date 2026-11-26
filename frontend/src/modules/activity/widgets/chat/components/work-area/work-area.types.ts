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

/** The agents of the workflows of the project, each as one rail item: the requirements workflow first, the one that answers a message about the app after. */
export interface WorkAgents {
  main: readonly WorkAgent[]
  assistance: readonly WorkAgent[]
}

/** What the user chose for an agent of the rail, which no endpoint stores yet. */
export interface WorkAgentChoice {
  /** The id of a model of the catalog; null for the default of the server. */
  model: string | null
  /** How hard the agent thinks; null when the model decides. */
  effort: string | null
}
