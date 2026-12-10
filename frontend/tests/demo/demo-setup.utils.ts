import { writeFile } from 'node:fs/promises'

import { request } from '@playwright/test'

import { frontendUrl, userViewUrl } from '../shared/backend-env.constants'
import { account, storageState } from './demo.data'

/**
 * Signs in at the host of each view, since a session cookie belongs to one host, and keeps both
 * sessions with the light theme. The account is made when the database does not have it yet.
 */
export default async function demoSetup() {
  const origins = [frontendUrl, userViewUrl]
  const cookies = []
  for (const origin of origins) {
    const context = await request.newContext({
      baseURL: origin,
      extraHTTPHeaders: { Origin: origin },
    })
    const credentials = { email: account.email, password: account.password }
    let response = await context.post('/api/v1/auth/login', { data: credentials })
    if (!response.ok()) {
      await context.post('/api/v1/auth/register', { data: account })
      response = await context.post('/api/v1/auth/login', { data: credentials })
    }
    if (!response.ok()) {
      throw new Error(`The demo account could not sign in: ${String(response.status())}`)
    }
    cookies.push(...(await context.storageState()).cookies)
    await context.dispose()
  }
  const themes = origins.map((origin) => ({
    origin,
    localStorage: [{ name: 'theme', value: 'light' }],
  }))
  await writeFile(storageState, JSON.stringify({ cookies, origins: themes }))
}
