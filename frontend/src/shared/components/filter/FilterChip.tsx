'use client'

import type { ComponentProps } from 'react'

interface FilterChipProps extends Omit<ComponentProps<'button'>, 'type'> {
  pressed: boolean
}

/**
 * One value of a filter, chosen or not. A chosen value has a soft fill of the primary color and an
 * outline, so that it stands out among the others, while Apply keeps the solid one and stays the
 * strongest part of the form. The pointer over a value darkens its fill.
 */
export function FilterChip({ pressed, ...props }: FilterChipProps) {
  return (
    <button
      type="button"
      aria-pressed={pressed}
      className="h-7 max-w-48 truncate rounded-md bg-foreground/5 px-3 text-sm text-foreground/70 transition-colors outline-none not-aria-pressed:hover:bg-foreground/15 not-aria-pressed:hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring/50 aria-pressed:bg-primary/15 aria-pressed:text-primary aria-pressed:inset-ring-1 aria-pressed:inset-ring-primary/60 aria-pressed:hover:bg-primary/25 motion-reduce:transition-none dark:aria-pressed:bg-primary/20 dark:aria-pressed:hover:bg-primary/30"
      {...props}
    />
  )
}
