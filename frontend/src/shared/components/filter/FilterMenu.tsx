'use client'

import { ListFilterIcon } from 'lucide-react'
import { useState } from 'react'

import { Badge } from '@/shared/components/ui/badge'
import { Button } from '@/shared/components/ui/button'
import { Popover, PopoverContent, PopoverTrigger } from '@/shared/components/ui/popover'

import { filterMessages } from './filter.constants'
import type { FilterField, FilterValues } from './filter.types'
import { activeFilterCount } from './filter.utils'
import { FilterChip } from './FilterChip'
import { useFilterDraft } from './hooks/useFilterDraft'

interface FilterMenuProps {
  fields: readonly FilterField[]
  /** The values applied to the list. */
  values: FilterValues
  onApply: (values: FilterValues) => void
}

/**
 * The button that filters a list, and the form it opens: a row of choices for each filter. What
 * the user chooses applies to the list only with Apply; closing the form drops it, and the form
 * opens again on the values applied. The button counts the filters applied.
 */
export function FilterMenu({ fields, values, onApply }: FilterMenuProps) {
  const [open, setOpen] = useState(false)
  const draft = useFilterDraft(values)
  const count = activeFilterCount(values)
  const hasNothingToClear = count === 0 && activeFilterCount(draft.values) === 0

  return (
    <Popover
      open={open}
      onOpenChange={(next) => {
        if (next) draft.reset()
        setOpen(next)
      }}
    >
      <PopoverTrigger asChild>
        <Button variant="outline">
          <ListFilterIcon aria-hidden />
          {filterMessages.open}
          {count > 0 && (
            <>
              <Badge aria-hidden variant="soft" color="primary" className="tabular-nums">
                {count}
              </Badge>
              <span className="sr-only">
                , {count} {filterMessages.applied}
              </span>
            </>
          )}
        </Button>
      </PopoverTrigger>
      <PopoverContent
        align="end"
        aria-label={filterMessages.title}
        className="w-96 max-w-popover gap-0 p-0"
      >
        <form
          onSubmit={(event) => {
            event.preventDefault()
            onApply(draft.values)
            setOpen(false)
          }}
        >
          <div className="flex flex-col gap-4 p-4">
            {fields.map((field) => (
              <fieldset key={field.key}>
                <legend className="mb-2 text-sm font-semibold">{field.label}</legend>
                <div className="flex flex-wrap gap-2">
                  {field.options.map((option) => (
                    <FilterChip
                      key={option.value}
                      pressed={draft.values[field.key]?.includes(option.value) ?? false}
                      onClick={() => {
                        draft.toggle(field, option.value)
                      }}
                    >
                      {option.label}
                    </FilterChip>
                  ))}
                </div>
              </fieldset>
            ))}
          </div>
          <div className="flex items-center justify-between border-t px-4 py-3">
            {/* A link in the color of the text, so that Apply stays the one action of the form. */}
            <Button
              type="button"
              variant="link"
              className="h-auto px-0 text-muted-foreground hover:text-foreground"
              disabled={hasNothingToClear}
              onClick={draft.clear}
            >
              {filterMessages.clear}
            </Button>
            <Button type="submit">{filterMessages.apply}</Button>
          </div>
        </form>
      </PopoverContent>
    </Popover>
  )
}
