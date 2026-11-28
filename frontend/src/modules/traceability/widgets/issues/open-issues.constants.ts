export const openIssuesMessages = {
  title: 'Open issues',
  description:
    'Each issue is a question the agents could not settle alone; each card says where it applies.',
  loadError: 'The open issues could not load.',
  between: 'Between',
  empty: {
    title: 'No issue is open.',
    description:
      'The agents record an issue when the interviews disagree, when a need is not clear, or when a check finds a problem.',
  },
} as const
