'use client'

import { useMarkProjectSeen } from '../hooks/useProjectNews'

/** Counts the activity of a project as seen while it is on show (`useMarkProjectSeen`). Renders nothing. */
export function ProjectSeen({ projectId }: { projectId: string }) {
  useMarkProjectSeen(projectId)
  return null
}
