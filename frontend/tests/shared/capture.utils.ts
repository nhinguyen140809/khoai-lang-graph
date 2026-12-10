import type { Locator, Page } from '@playwright/test'

// The badge and the error overlay of the dev server.
const HIDDEN = 'nextjs-portal { display: none !important; }'

/** What a screenshot takes, when it is not the window as it is. */
export interface CaptureOptions {
  /** The part of the page to take, when the state changes only that part, such as the status bar. */
  part?: Locator
  /** What the pointer is over when the state is taken. */
  hover?: Locator
  /** Takes the whole length of the page instead of the window. */
  fullPage?: boolean
}

/**
 * Waits until the page shows what it loads. A state that loads never gets an answer, and a run that
 * streams keeps the network busy, so the wait for the network gives up after a while and the page is
 * taken as it is.
 */
async function settle(page: Page) {
  await page.waitForLoadState('networkidle', { timeout: 5_000 }).catch(() => undefined)
  await page.evaluate(async () => {
    await document.fonts.ready
  })
}

/** Takes the page, as it is now, into the file. */
export async function capture(
  page: Page,
  file: string,
  { part, hover, fullPage = false }: CaptureOptions = {},
) {
  await settle(page)
  // A step that clicks leaves the pointer over a row or a button, which would show it hovered.
  await page.mouse.move(0, 0)
  await hover?.hover()
  const options = { path: file, animations: 'disabled', style: HIDDEN } as const
  if (part !== undefined) {
    await part.screenshot(options)
    return
  }
  if (!fullPage) {
    await page.screenshot(options)
    return
  }
  // The pages scroll inside the frame, not the document, so a full page capture holds one
  // window only: the window grows to the height of the content for one capture, then back.
  const size = page.viewportSize()
  if (size === null) return
  const { content, chrome } = await page.evaluate(() => {
    const areas = [...document.querySelectorAll<HTMLElement>('[data-slot="scroll-area-viewport"]')]
    const content = Math.max(document.body.scrollHeight, ...areas.map((area) => area.scrollHeight))
    const area = areas[0]?.clientHeight
    return { content, chrome: area === undefined ? 0 : window.innerHeight - area }
  })
  await page.setViewportSize({
    width: size.width,
    height: Math.max(size.height, content + chrome),
  })
  await page.evaluate(
    () =>
      new Promise((resolve) => {
        requestAnimationFrame(() => {
          resolve(null)
        })
      }),
  )
  await page.screenshot(options)
  await page.setViewportSize(size)
}
