import { cn } from 'cn'
import type { ComponentProps, ReactNode } from 'react'

import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/shared/components/ui/card'

/** A card of the page: a title, a short description, and the samples. */
export function SampleCard({
  title,
  description,
  className,
  columns = false,
  picture,
  children,
}: {
  title: string
  description: ReactNode
  /** Classes of the card content, which lays out the samples. */
  className?: string
  /**
   * Flows the samples into columns by the width of the card, one, two or three, each sample whole
   * in a column. It replaces `className`.
   */
  columns?: boolean
  /** The address of a picture behind the samples: the material of a surface that floats over
   * them has something to show through it. */
  picture?: string
  children: ReactNode
}) {
  return (
    <Card className="@container">
      <CardHeader>
        <CardTitle>{title}</CardTitle>
        <CardDescription>{description}</CardDescription>
      </CardHeader>
      <CardContent
        className={cn(
          picture !== undefined && 'relative isolate',
          columns
            ? 'columns-1 gap-x-8 *:mb-5 *:break-inside-avoid @2xl:columns-2 @5xl:columns-3'
            : className,
        )}
      >
        {picture !== undefined && (
          // A local asset of a page that exists only in development.
          // eslint-disable-next-line @next/next/no-img-element
          <img
            alt=""
            src={picture}
            className="pointer-events-none absolute inset-0 -z-10 size-full object-cover"
          />
        )}
        {children}
      </CardContent>
    </Card>
  )
}

/** A small monospaced caption that names the sample next to it: a variant, a token, a tag. */
export function SampleLabel({ className, ...props }: ComponentProps<'span'>) {
  return <span className={cn('font-mono text-3xs text-muted-foreground', className)} {...props} />
}

/** A captioned group of samples, for example one variant of a component in every color. */
export function SampleGroup({
  label,
  className,
  children,
}: {
  label: string
  className?: string
  children: ReactNode
}) {
  return (
    <div className={cn('flex flex-col gap-1.5', className)}>
      <SampleLabel>{label}</SampleLabel>
      {children}
    </div>
  )
}
