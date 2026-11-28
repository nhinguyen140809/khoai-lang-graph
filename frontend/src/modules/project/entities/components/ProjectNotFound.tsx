'use client'

import Link from 'next/link'

import { NotFoundScreen, NotFoundState } from '@/shared/components/state'
import { Button } from '@/shared/components/ui/button'
import { useView } from '@/shared/lib/view'

import { useProjectPages } from '../projects/hooks/useProjectPages'
import { projectMessages } from '../projects/projects.constants'

/**
 * The page of an address whose project does not exist, with the way to the other projects: a screen
 * of its own on the desk of the user view, and a quiet state inside the frame of the developer view,
 * which stays in use.
 */
export function ProjectNotFound() {
  const pages = useProjectPages()
  const view = useView()
  const NotFound = view === 'user' ? NotFoundScreen : NotFoundState

  return (
    <NotFound
      title={projectMessages.notFound}
      description={projectMessages.notFoundHint}
      action={
        <Button asChild>
          <Link href={pages.start()}>{projectMessages.all}</Link>
        </Button>
      }
    />
  )
}
