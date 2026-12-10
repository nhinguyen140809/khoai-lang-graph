import path from 'node:path'

import type { Locator, Page } from '@playwright/test'

import { capture, type CaptureOptions } from '../shared/capture.utils'
import { test } from '../shared/fixtures.utils'
import type { UserSteps } from '../shared/steps'

const SCREENSHOTS = path.join(import.meta.dirname, '../../screenshots')

/** What the test of a state gets: the page, the user on it, and `shoot` that takes the state. */
interface ShotFixtures {
  page: Page
  user: UserSteps
  shoot: (options?: CaptureOptions) => Promise<void>
}

/**
 * Declares the test of one state of a page; the states of a page are numbered in the order
 * declared. `at` declares a state that an address alone shows.
 */
interface ShotTest {
  (name: string, body: (fixtures: ShotFixtures) => Promise<void>): void
  at: (name: string, address: string, options?: Pick<CaptureOptions, 'fullPage'>) => void
}

/** Waits until the mocks control the page, which is when the app renders and loads its data. */
async function waitForMocks(page: Page) {
  await page.waitForFunction(() => navigator.serviceWorker.controller !== null)
}

function slug(text: string) {
  return text
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-|-$/g, '')
}

/**
 * Declares the states of a page. Each one is a test of the same shape as an E2E test, which
 * reaches the state and calls `shoot()` to take it into screenshots/<window>-<theme>/. A file
 * starts with the name of the page and the number of the state, so that the files of a page sort
 * in the order in which its states are declared. A state waits for what it shows before `shoot()`,
 * such as an error that appears after the app tries again.
 */
/** Scrolls the page until the element shows, inside the scroll area of the frame; a state reads at one place of a long page with it. */
export async function scrollTo(target: Locator) {
  await target.scrollIntoViewIfNeeded()
}

export function screenshots(pageName: string, declare: (shot: ShotTest) => void) {
  test.describe(pageName, () => {
    // The tests of a file are declared in the same order in every worker, so the numbers agree.
    let count = 0
    const shot: ShotTest = Object.assign(declareOne, { at })
    declare(shot)

    function at(name: string, address: string, options?: Pick<CaptureOptions, 'fullPage'>) {
      declareOne(name, async ({ page, shoot }) => {
        await page.goto(address)

        await shoot(options)
      })
    }

    function declareOne(name: string, body: (fixtures: ShotFixtures) => Promise<void>) {
      count += 1
      const file = `${slug(pageName)}--${String(count).padStart(2, '0')}-${slug(name)}.png`
      test(name, async ({ page, user }, testInfo) => {
        const shoot = async (options?: CaptureOptions) => {
          await waitForMocks(page)
          await capture(page, path.join(SCREENSHOTS, testInfo.project.name, file), options)
        }
        await body({ page, user, shoot })
      })
    }
  })
}
