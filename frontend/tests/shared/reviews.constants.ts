/** What the chat says above the questions that an agent asks inside its step. */
export const agentAskPrompt =
  'A few questions about what only you can decide, so that I can go on. Answer what you can; any of them may be left blank.'

/** The reviews, by the node that asks for them, that a run can be set to stop at. */
export const reviewNodes = {
  personas: 'checkpoint_personas',
  analysis: 'checkpoint_analysis',
  specification: 'checkpoint_spec',
} as const

/**
 * The reviews of a run that stops at all of them, in the order it reaches them: what the status bar
 * says while it waits, what the chat asks, and the option of the review that approves.
 */
export const reviewsInOrder = [
  {
    node: reviewNodes.personas,
    status: 'Finalizing the interviewees',
    prompt: 'I proposed the interviewees. Check that they cover the people who matter.',
    approve: 'Approve the interviewees',
    approveKey: 'approve',
  },
  {
    node: reviewNodes.analysis,
    status: 'Reviewing the analysis',
    prompt:
      'I wrote the requirements analysis and found open questions. Check them, then approve it.',
    approve: 'Approve analysis',
    approveKey: 'accept',
  },
  {
    node: reviewNodes.specification,
    status: 'Reviewing the specification',
    prompt: 'Review the requirement specification. Mark it OK, or not OK with feedback.',
    approve: 'Approve the specification',
    approveKey: 'ok',
  },
] as const
