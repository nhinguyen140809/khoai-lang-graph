import { readFile, writeFile } from 'node:fs/promises'
import path from 'node:path'

import type { Page } from '@playwright/test'

import { capture, type CaptureOptions } from '../shared/capture.utils'
import { demoOutput, runFile } from './demo.data'

/** The project and the run that the demonstration made, kept for the next steps. */
export interface DemoRun {
  projectId: string
  runId: string
}

export async function readDemoRun(): Promise<DemoRun | null> {
  const text = await readFile(runFile, 'utf8').catch(() => null)
  return text === null ? null : (JSON.parse(text) as DemoRun)
}

export async function saveDemoRun(run: DemoRun) {
  await writeFile(runFile, JSON.stringify(run))
}

/** Takes the page into the output folder of the demonstration under this name. */
export async function shootDemo(page: Page, name: string, options?: CaptureOptions) {
  await capture(page, path.join(demoOutput, `${name}.png`), options)
}
