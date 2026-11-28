import { notFound } from 'next/navigation'
import { Suspense } from 'react'

import { DesignSystemPage } from '@/modules/design-system/widgets/showcase'
import { isProduction } from '@/shared/config/env'

// Pages are kept, hidden, when the user leaves them (Cache Components), so a tab that is visited
// again shows its state as it was left. The page is allowed to block, as it did before.
export const instant = false

export default function Page() {
  // A page for reviewing the design system while developing; production builds answer 404.
  if (isProduction) {
    notFound()
  }
  // The open tab is read from the address, which needs a boundary above it. The page sits on a
  // picture, so a material that floats over it, a dialog or the palette, has something to show
  // through it.
  return (
    <Suspense>
      <div className="relative isolate">
        {/* A local asset of a page that exists only in development. */}
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img
          alt=""
          src="/card-bg.jpg"
          className="pointer-events-none fixed inset-0 -z-10 size-full object-cover"
        />
        <DesignSystemPage />
      </div>
    </Suspense>
  )
}
