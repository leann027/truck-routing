// Pure helpers over the POST /api/plan response: no React, no map.

export const LEVELS = ['low', 'moderate', 'high', 'severe', 'no_travel'] as const
export type LevelName = (typeof LEVELS)[number]
export const LEVEL_LABELS = ['Low', 'Moderate', 'High', 'Severe', 'No travel']
export const LEVEL_COLORS = ['#a9c4b1', '#f2c230', '#f08a24', '#d6342c', '#7a1020']

export interface Checkpoint {
  mile: number
  lat: number
  lon: number
  eta: string // ISO 8601, UTC
  miles_covered: number
  wind_mph: number
  rain_in: number
  snow_in: number
  level: number // 0..4, index into LEVELS
}

export interface Route {
  polyline: string // HERE flexible polyline
  duration_s: number
  avg_risk: number
  miles_by_level: Record<LevelName, number>
  checkpoints: Checkpoint[]
}

export interface HeatCell {
  type: 'Feature'
  geometry: { type: 'Point'; coordinates: [number, number] }
  properties: Record<string, number> // h0..h48: risk level at each hour after departure
}

export interface Plan {
  routes: Route[]
  recommended: number
  postpone: boolean
  heatmap: { type: 'FeatureCollection'; spacing_deg: number; features: HeatCell[] } // an even grid around the routes
}

export const SLIDER_HOURS = 48

export const routeName = (index: number) => `Route ${'ABC'[index] ?? index + 1}`

/** When the truck reaches the destination: the last checkpoint's ETA. */
export const arrival = (route: Route) => route.checkpoints[route.checkpoints.length - 1].eta

export const totalMiles = (route: Route) => LEVELS.reduce((sum, level) => sum + route.miles_by_level[level], 0)

/** Miles at High or worse: what the driver should avoid. */
export const riskyMiles = (route: Route) =>
  route.miles_by_level.high + route.miles_by_level.severe + route.miles_by_level.no_travel

export function formatDuration(seconds: number) {
  const minutes = Math.round(seconds / 60)
  if (minutes < 60) return `${minutes} min`
  return `${Math.floor(minutes / 60)} h ${String(minutes % 60).padStart(2, '0')} min`
}

export const formatMiles = (miles: number) => `${Math.round(miles).toLocaleString('en-US')} mi`

/** The level a route's average risk rounds to, for its badge. */
export const averageLevel = (route: Route) => Math.min(4, Math.round(route.avg_risk))

/** One line on why the recommended route wins, compared with the fastest one. */
export function recommendationReason(plan: Plan) {
  const best = plan.routes[plan.recommended]
  const fastest = plan.routes.reduce((f, route, i) => (route.duration_s < plan.routes[f].duration_s ? i : f), 0)
  if (fastest === plan.recommended) {
    return riskyMiles(best) > 0
      ? 'The fastest route, and the safest of the options.'
      : 'The fastest route, with no high-risk weather on the way.'
  }
  const extra = formatDuration(best.duration_s - plan.routes[fastest].duration_s)
  const avoided = riskyMiles(plan.routes[fastest]) - riskyMiles(best)
  return avoided > 0
    ? `Avoids ${formatMiles(avoided)} of high-risk weather on ${routeName(fastest)}, for ${extra} more.`
    : `Lower weather risk than the faster ${routeName(fastest)}, for ${extra} more.`
}

/** Highest heatmap level at each slider hour, so the UI can say when the corridor is calm. */
export function worstLevelByHour(plan: Plan) {
  return Array.from({ length: SLIDER_HOURS + 1 }, (_, h) =>
    plan.heatmap.features.reduce((worst, cell) => Math.max(worst, cell.properties[`h${h}`] ?? 0), 0),
  )
}

/**
 * Formats UTC instants as wall-clock time at the origin, the clock the driver typed the departure in.
 * The offset comes from the departure itself: its local value against mile 0's UTC ETA.
 */
export function originClock(plan: Plan, departureLocal: string) {
  const offset = new Date(departureLocal).getTime() - new Date(plan.routes[0].checkpoints[0].eta).getTime()
  return (utc: string | number) =>
    new Date(new Date(utc).getTime() + offset).toLocaleString('en-US', { weekday: 'short', hour: 'numeric', minute: '2-digit' })
}

/**
 * The next whole hour on New York's wall clock, as a datetime-local value. The east coast is the earliest US
 * clock, so this hour is still ahead at any US origin, and the plan shows the weather coming now.
 */
export function defaultDeparture(now = new Date()) {
  const next = new Date(now.getTime() + 3_600_000)
  const parts = Object.fromEntries(
    new Intl.DateTimeFormat('en-US', { timeZone: 'America/New_York', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', hourCycle: 'h23' })
      .formatToParts(next)
      .map((p) => [p.type, p.value]),
  )
  return `${parts.year}-${parts.month}-${parts.day}T${parts.hour}:00`
}
