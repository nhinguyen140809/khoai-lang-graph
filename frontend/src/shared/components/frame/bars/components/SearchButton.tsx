'use client'

import { cn } from 'cn'
import { SearchIcon } from 'lucide-react'

import { Kbd, KbdGroup } from '@/shared/components/ui/kbd'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/shared/components/ui/tooltip'
import { ariaKeyShortcuts, hotkeyKeys, useModifierKeyName } from '@/shared/lib/hotkey'

import { useCommandPalette } from '../../palette/hooks/useCommandPalette'
import { paletteHotkey } from '../../palette/palette.constants'

interface SearchButtonProps {
  /**
   * How much room the search takes: the full phrase with the hotkey beside it, or the short word
   * with the hotkey in a tooltip instead.
   */
  size?: 'default' | 'sm'
}

/** Looks like a search box and opens the command palette, as its hotkey does. */
export function SearchButton({ size = 'default' }: SearchButtonProps) {
  const { setOpen: setPaletteOpen } = useCommandPalette()
  const modifier = useModifierKeyName()
  const keys = hotkeyKeys(paletteHotkey, modifier)
  const hotkeys = (
    <KbdGroup aria-hidden>
      {keys.map((key) => (
        <Kbd key={key}>{key}</Kbd>
      ))}
    </KbdGroup>
  )

  const search = (
    <button
      type="button"
      aria-keyshortcuts={ariaKeyShortcuts(paletteHotkey)}
      onClick={() => {
        setPaletteOpen(true)
      }}
      className={cn(
        'flex h-9 min-w-0 items-center gap-2 text-sm text-muted-foreground transition-colors outline-none focus-visible:ring-2 focus-visible:ring-ring/30',
        size === 'sm'
          ? 'w-fit px-3 hover:text-foreground'
          : 'w-md rounded-lg border border-input bg-background px-3 hover:bg-muted focus-visible:border-ring',
      )}
    >
      <SearchIcon aria-hidden className="size-4 shrink-0" />
      <span className="truncate">{size === 'sm' ? 'Search' : 'Search or run a command'}</span>
      {size === 'sm' ? undefined : <span className="ml-auto">{hotkeys}</span>}
    </button>
  )

  if (size === 'sm') {
    return (
      <Tooltip>
        <TooltipTrigger asChild>{search}</TooltipTrigger>
        <TooltipContent>{hotkeys}</TooltipContent>
      </Tooltip>
    )
  }

  return search
}
