import type { Plan } from './trip'

export interface TripRequest {
  origin: string
  destination: string
  departure: string // local time at the origin, "2026-12-07T08:00"
  load_lb: number
  interval_mi: 10 | 25 | 50
}

/** POST api/plan (relative: the app lives under a path prefix). Errors carry the server's message for the user. */
export async function planTrip(trip: TripRequest, signal?: AbortSignal): Promise<Plan> {
  let response: Response
  try {
    response = await fetch('api/plan', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(trip),
      signal,
    })
  } catch (error) {
    if (signal?.aborted) throw error
    throw new Error('Could not reach the server. Check your connection and try again.')
  }
  const body = await response.json().catch(() => null)
  if (!response.ok) throw new Error(body?.error ?? `The server answered ${response.status}. Try again in a minute.`)
  return body as Plan
}
