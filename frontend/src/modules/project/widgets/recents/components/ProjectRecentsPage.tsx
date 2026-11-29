'use client'

import { PlusIcon } from 'lucide-react'
import { useId, useState } from 'react'

import {
  projectFiltersOf,
  type ProjectStatus,
  projectStatusLabels,
  useProjectFilterFields,
} from '@/modules/project/entities'
import { createProjectMessages, useOpenProjectPrompt } from '@/modules/project/features/create'
import { useRestoreProjectNews } from '@/modules/project/features/news'
import { FilterMenu, type FilterValues, noFilters } from '@/shared/components/filter'
import { Button } from '@/shared/components/ui/button'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/shared/components/ui/tabs'
import { useWording } from '@/shared/lib/view'

import { projectRecentsMessages } from '../project-recents.constants'
import { ProjectList } from './ProjectRecentsList'
import { ProjectSearch } from './ProjectSearch'

/** The tabs of the page, in their order. */
const tabStatuses: readonly ProjectStatus[] = ['active', 'archived']

/**
 * The page of every project of the user on the desk: its title, then the tabs Active
 * and Archived at the left, with the search, the filters and the button that starts a project at
 * the right, then the projects of the tab on show that match the search and the filters, the latest
 * activity first, a page at a time. A row links to the chat of its project and has the menu of its
 * actions.
 * @view user
 */
export function ProjectRecentsPage() {
  const headingId = useId()
  const [status, setStatus] = useState<ProjectStatus>('active')
  const [search, setSearch] = useState('')
  // Kept with the page, as the search and the tab are: they do not go to the address.
  const [filterValues, setFilterValues] = useState<FilterValues>(noFilters)
  const filterFields = useProjectFilterFields()
  const openProjectPrompt = useOpenProjectPrompt()
  useRestoreProjectNews()

  return (
    <section
      aria-labelledby={headingId}
      className="mx-auto flex w-full max-w-3xl flex-1 flex-col gap-4 px-6 pt-6 pb-8"
    >
      <h1 id={headingId} className="text-xl font-semibold">
        {projectRecentsMessages.title}
      </h1>
      <Tabs
        value={status}
        onValueChange={(value) => {
          setStatus(value === 'archived' ? 'archived' : 'active')
        }}
        className="flex-1 gap-4"
      >
        <div className="flex flex-wrap items-center gap-2">
          <TabsList>
            {tabStatuses.map((tab) => (
              <StatusTab key={tab} status={tab} />
            ))}
          </TabsList>
          <div className="ml-auto flex items-center gap-2">
            <ProjectSearch value={search} onValueChange={setSearch} />
            <FilterMenu fields={filterFields} values={filterValues} onApply={setFilterValues} />
            <Button
              onClick={() => {
                openProjectPrompt()
              }}
            >
              <PlusIcon aria-hidden />
              <span className="max-sm:sr-only">{createProjectMessages.create}</span>
            </Button>
          </div>
        </div>
        {tabStatuses.map((tab) => (
          <TabsContent key={tab} value={tab} className="flex flex-col">
            <ProjectList
              status={tab}
              search={search}
              filters={projectFiltersOf(filterValues)}
              onClearFilters={() => {
                setFilterValues(noFilters)
              }}
            />
          </TabsContent>
        ))}
      </Tabs>
    </section>
  )
}

/** The tab of one status, named as the view on show names it. */
function StatusTab({ status }: { status: ProjectStatus }) {
  return <TabsTrigger value={status}>{useWording(projectStatusLabels[status])}</TabsTrigger>
}
