import type { z } from 'zod'

import { type ApiError, toApiError } from '../error'
import { HttpHeader, HttpMethod, MediaType } from '../http'
import { apiUrl } from './api-url.utils'

interface ApiRequestOptions {
  /** What the request does, for the error message: "load projects" gives "Failed to load projects". */
  action: string
  method?: HttpMethod
  /** A JSON body, or a `FormData` for a file upload. */
  body?: unknown
  /**
   * For a change of a record: the version the user read, sent in `If-Match`. A record that moved on
   * since answers a version conflict.
   */
  readVersion?: number
  /** For a request that starts work: a repeat with the same key does not do the work again. */
  idempotencyKey?: string
}

// The ApiError of an answer with an error status; its body is read when it is JSON.
async function readError(response: Response, action: string): Promise<ApiError> {
  let body: unknown = null
  try {
    body = await response.json()
  } catch {
    // No JSON body: the error keeps the plain message.
  }
  return toApiError(response.status, body, `Failed to ${action} (HTTP ${String(response.status)})`)
}

// Sends one request; an error status becomes an ApiError.
async function send(
  path: string,
  { action, method = HttpMethod.Get, body, readVersion, idempotencyKey }: ApiRequestOptions,
): Promise<Response> {
  // A form is sent as it is, and the browser sets its content type with the boundary of its parts.
  const isForm = body instanceof FormData
  const requestHeaders: Record<string, string> =
    body === undefined || isForm ? {} : { [HttpHeader.ContentType]: MediaType.Json }
  if (readVersion !== undefined) requestHeaders[HttpHeader.IfMatch] = String(readVersion)
  if (idempotencyKey !== undefined) requestHeaders[HttpHeader.IdempotencyKey] = idempotencyKey
  const init: RequestInit = { method, headers: requestHeaders }
  if (body !== undefined) init.body = isForm ? body : JSON.stringify(body)
  const response = await fetch(apiUrl(path), init)
  if (!response.ok) throw await readError(response, action)
  return response
}

/** Sends one request to the API and parses the JSON response with `schema`. */
export async function apiRequest<T>(
  path: string,
  schema: z.ZodType<T>,
  options: ApiRequestOptions,
): Promise<T> {
  const response = await send(path, options)
  return schema.parse(await response.json())
}

/** Sends a request whose answer has no body to read, such as `204 No Content`. */
export async function apiCommand(path: string, options: ApiRequestOptions): Promise<void> {
  await send(path, { method: HttpMethod.Post, ...options })
}
