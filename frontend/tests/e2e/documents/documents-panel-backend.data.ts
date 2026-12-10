export const idea = 'A web app where students book study rooms'

/** The documents the side panel lists for a project that has finished, in the order it lists them. */
export const panelDocuments = [
  'Interview plan',
  'Research corpus',
  'Interviewees',
  'Interview transcript',
  'Requirements analysis',
  'Requirement specification',
  'User stories',
  'Verification report',
]

/** A document opened from the panel: the name in the panel, and the heading its page shows, a part with its count. */
export const openedDocuments = [
  { name: 'Requirement specification', shows: /^Purpose$/ },
  { name: 'Interviewees', shows: /^Interviewee \(\d+\)$/ },
]
