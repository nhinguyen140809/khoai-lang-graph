import Link from 'next/link'

import { NotFoundScreen } from '@/shared/components/state'
import { Button } from '@/shared/components/ui/button'
import { routes } from '@/shared/routes'

export default function NotFound() {
  return (
    <NotFoundScreen
      isPage
      title="Page not found"
      description="No page exists at this address. Check the link, or go back to the app."
      action={
        <Button asChild>
          <Link href={routes.home()}>Back to the app</Link>
        </Button>
      }
    />
  )
}
