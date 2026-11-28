'use client'

import './styles.css'

import { FailedScreen } from '@/shared/components/state'

interface GlobalErrorProps {
  error: Error
  retry: () => void
}

/**
 * The last error boundary, for an error of the root layout, such as its providers. It replaces the
 * root layout, so it renders the document itself, without the providers: it shows in the light
 * theme.
 */
export default function GlobalError({ error, retry }: GlobalErrorProps) {
  return (
    <html lang="en">
      <body>
        <FailedScreen message={error.message} onRetry={retry} />
      </body>
    </html>
  )
}
