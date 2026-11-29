import { ChevronDownIcon, PlayIcon, PlusIcon, SquareIcon, Trash2Icon } from 'lucide-react'

import { Button } from '@/shared/components/ui/button'
import { ButtonGroup } from '@/shared/components/ui/button-group'
import { Code } from '@/shared/components/ui/code'
import { DisabledReason } from '@/shared/components/ui/disabled-reason'
import { Spinner } from '@/shared/components/ui/spinner'
import { fills, tones } from '@/shared/lib/tone'

import { toneIcons } from '../../../design-system.constants'
import type { CardEntry } from '../../../design-system.types'
import { SampleCard, SampleGroup } from '../../Sample'

const shadcnVariants = ['default', 'secondary', 'outline', 'ghost', 'destructive', 'link'] as const

export function ButtonsCard() {
  return (
    <SampleCard
      picture="/card-bg.jpg"
      title="Buttons"
      description={
        <>
          <Code>variant</Code> is the fill, <Code>color</Code> the meaning; sizes, groups, and
          states.
        </>
      }
      columns
    >
      {fills.map((variant) => (
        <SampleGroup key={variant} label={variant}>
          <div className="flex flex-wrap gap-1.5">
            {tones.map((color) => {
              const Icon = toneIcons[color]
              return (
                <Button key={color} size="sm" variant={variant} color={color}>
                  <Icon data-icon="inline-start" />
                  {color}
                </Button>
              )
            })}
          </div>
        </SampleGroup>
      ))}
      <SampleGroup label="shadcn/ui names">
        <div className="flex flex-wrap gap-2">
          {shadcnVariants.map((variant) => (
            <Button key={variant} variant={variant}>
              {variant}
            </Button>
          ))}
        </div>
      </SampleGroup>
      <div className="flex flex-wrap items-center gap-2">
        <Button size="xs">Extra small</Button>
        <Button size="sm">Small</Button>
        <Button>Default</Button>
        <Button size="lg">Large</Button>
        <Button size="icon" variant="outline" aria-label="Add item">
          <PlusIcon />
        </Button>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <ButtonGroup>
          <Button variant="outline">
            <PlayIcon />
            Run
          </Button>
          <Button variant="outline" size="icon" aria-label="Run options">
            <ChevronDownIcon />
          </Button>
        </ButtonGroup>
        <Button disabled>
          <Spinner />
          Running
        </Button>
        <DisabledReason reason="Documents cannot change while the agents work.">
          <Button disabled>Edit</Button>
        </DisabledReason>
        <Button variant="solid" color="destructive">
          <SquareIcon />
          Stop run
        </Button>
        <Button variant="ghost" color="destructive" size="icon" aria-label="Delete item">
          <Trash2Icon />
        </Button>
      </div>
    </SampleCard>
  )
}

export const buttonsCardEntry = {
  id: 'buttons',
  label: 'Buttons',
  section: 'actions',
  span: 6,
  keywords: 'button variant size group spinner disabled DisabledReason',
  View: ButtonsCard,
} satisfies CardEntry
