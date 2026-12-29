export const idea = 'A web app where students book study rooms'

/**
 * What the scripted planner notes: the finding that it hands in. What it was doing, the user read
 * while it worked, so the hand-in keeps only its findings.
 */
export const plannerNotes = [
  { kind: 'finding', text: 'The idea does not say who **approves** a session.' },
]

/**
 * The tool of each call that the scripted corpus builder notes: its two searches, then each page
 * that it keeps.
 */
export const corpusToolNotes = [
  'web_search',
  'web_search',
  'sources_select',
  'sources_select',
  'sources_select',
]

/** What the scripted interviewer tells the user when it stops an interview. */
export const interviewReport =
  'I finished the interview and noted what matters most to this person.'
