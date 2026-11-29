'use client'

import { Maximize2Icon, Minimize2Icon } from 'lucide-react'

import { Button } from '@/shared/components/ui/button'

import { useWorkMode } from '../hooks/useWorkMode'
import { openWorkButtonId, workAreaMessages } from '../work-area.constants'

/**
 * What the button draws and says in each mode: it offers the way into the other one. It turns the
 * work area over: it opens the playground, where the stack holds itself open and the chat gives
 * its island up; from there it comes back to the chat.
 */
const buttonForms = {
  // While the chat is open, the button offers to fold it into itself; from the playground, it
  // offers to spread the chat back out.
  chat: { icon: Minimize2Icon, label: workAreaMessages.openPlayground },
  playground: { icon: Maximize2Icon, label: workAreaMessages.openChat },
} as const

export function OpenWorkButton() {
  const { mode, toggle } = useWorkMode()
  const form = buttonForms[mode]

  return (
    <Button
      type="button"
      id={openWorkButtonId}
      variant="ghost"
      color="neutral"
      size="sm"
      onClick={toggle}
    >
      <form.icon aria-hidden />
      <span>{form.label}</span>
    </Button>
  )
}
