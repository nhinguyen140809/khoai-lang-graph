'use client'

import { type Project, projectNewsLook } from '@/modules/project/entities'
import { ColoredText } from '@/shared/components/ui/colored-text'
import { inView, useView, useWording } from '@/shared/lib/view'

import { useProjectNews } from '../hooks/useProjectNews'

/**
 * The mark of a project with news, for a list that leads to the projects, so none of them is on
 * show; nothing for a project without news. The list reads what the user has seen with
 * `useRestoreProjectNews`.
 */
export function ProjectNewsMark({ project }: { project: Project }) {
  const hasNews = useProjectNews(project, false)
  const view = useView()
  const label = useWording(projectNewsLook.label)
  if (!hasNews) return null

  const look = {
    tone: inView(projectNewsLook.tone, view),
    icon: inView(projectNewsLook.icon, view),
  }
  return (
    <ColoredText color={look.tone} className="flex" title={label}>
      <look.icon className="size-3.5" aria-label={label} />
    </ColoredText>
  )
}
