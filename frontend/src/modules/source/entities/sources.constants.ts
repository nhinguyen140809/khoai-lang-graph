/** The largest file that an upload accepts, in bytes: 10 MB, counted in thousands as the API counts it. */
export const sourceMaxBytes = 10 * 1000 * 1000

export const sourcesPageSize = 50

/** The scope, in the store of the files chosen to be attached, of the sources chosen for a project that does not exist yet. */
export const newProjectSourcesScope = 'new-project-sources'
