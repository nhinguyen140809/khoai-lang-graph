import { defineConfig, devices } from '@playwright/test'

import { demoDatabase, storageState } from './tests/demo/demo.data'
import {
  backendPort,
  backendUrl,
  frontendPort,
  frontendUrl,
  userViewUrl,
} from './tests/shared/backend-env.constants'

// The specs import the config of the app, which reads NODE_ENV; see playwright.config.ts.
const env = process.env as { NODE_ENV?: string }
env.NODE_ENV ||= 'development'

/**
 * The demonstration: the app on the real backend with the real models of backend/.env, on a
 * database of its own, taken in the light theme. It reuses the servers that already run on the
 * ports, so that a run goes on when a spec stops.
 */
export default defineConfig({
  testDir: './tests/demo',
  globalSetup: './tests/demo/demo-setup.utils.ts',
  workers: 1,
  retries: 0,
  reporter: 'list',
  // A real model takes long to decide what a message is.
  expect: { timeout: 180_000 },
  use: {
    ...devices['Desktop Chrome'],
    viewport: { width: 1280, height: 800 },
    deviceScaleFactor: 2,
    baseURL: frontendUrl,
    storageState,
  },
  webServer: [
    {
      command: `uv run uvicorn khoailanggraph.main:app --port ${String(backendPort)}`,
      cwd: '../backend',
      url: `${backendUrl}/health`,
      reuseExistingServer: true,
      env: {
        DATABASE_URL: `sqlite+aiosqlite:///${demoDatabase}`,
        CSRF_ALLOWED_ORIGINS: JSON.stringify([frontendUrl, userViewUrl]),
        RATE_LIMIT_MAX_REQUESTS: '100000',
      },
    },
    {
      command: `pnpm exec next dev --port ${String(frontendPort)}`,
      url: frontendUrl,
      reuseExistingServer: true,
      timeout: 120_000,
      env: { API_PROXY_TARGET: backendUrl },
    },
  ],
})
