import { describe, expect, it } from 'vitest'
import { defaultDeparture, formatDuration, originClock, formatMiles, recommendationReason, riskyMiles, worstLevelByHour, type Plan, type Route } from './trip'

function route(duration_s: number, high = 0, severe = 0, no_travel = 0): Route {
  return {
    polyline: '',
    duration_s,
    avg_risk: 0,
    miles_by_level: { low: 500, moderate: 0, high, severe, no_travel },
    checkpoints: [],
  }
}

function plan(routes: Route[], recommended: number, cells: Record<string, number>[] = []): Plan {
  return {
    routes,
    recommended,
    postpone: false,
    heatmap: {
      type: 'FeatureCollection',
      spacing_deg: 0.5,
      features: cells.map((properties) => ({ type: 'Feature', geometry: { type: 'Point', coordinates: [0, 0] }, properties })),
    },
  }
}

describe('formatting', () => {
  it('shows hours and zero-padded minutes', () => {
    expect(formatDuration(53_069)).toBe('14 h 44 min') // 884.48 min rounds to 884 = 14 h 44 min
    expect(formatDuration(3_600 + 5 * 60)).toBe('1 h 05 min')
    expect(formatDuration(45 * 60)).toBe('45 min')
  })

  it('rounds miles and groups thousands', () => {
    expect(formatMiles(1003.72)).toBe('1,004 mi')
  })

  it('counts High, Severe and No travel miles as risky', () => {
    expect(riskyMiles(route(0, 10, 20, 5))).toBe(35)
  })
})

describe('recommendation reason', () => {
  it('names the miles avoided on the faster route and the extra time', () => {
    const reason = recommendationReason(plan([route(36_000, 120, 40), route(38_700)], 1))
    expect(reason).toBe('Avoids 160 mi of high-risk weather on Route A, for 45 min more.')
  })

  it('says when the recommended route is also the fastest and calm', () => {
    expect(recommendationReason(plan([route(36_000), route(38_000)], 0))).toBe(
      'The fastest route, with no high-risk weather on the way.',
    )
  })

  it('falls back to lower risk when no risky miles are avoided', () => {
    expect(recommendationReason(plan([route(36_000), route(37_800)], 1))).toBe(
      'Lower weather risk than the faster Route A, for 30 min more.',
    )
  })
})

describe('worst level by hour', () => {
  it('takes the highest level among cells at each hour', () => {
    const worst = worstLevelByHour(plan([route(1)], 0, [{ h0: 0, h1: 2 }, { h0: 1, h1: 0 }]))
    expect(worst.slice(0, 3)).toEqual([1, 2, 0]) // h2 is missing from both cells: calm
    expect(worst).toHaveLength(49)
  })
})

describe('origin clock', () => {
  it('shows UTC times on the clock of the departure the driver typed', () => {
    const trip = plan([{ ...route(1), checkpoints: [{ eta: '2026-12-07T14:00:00+00:00' } as Route['checkpoints'][0]] }], 0)
    const clock = originClock(trip, '2026-12-07T08:00') // Chicago, UTC-6
    expect(clock('2026-12-07T14:00:00+00:00')).toBe('Mon 8:00 AM')
    expect(clock('2026-12-08T04:37:00+00:00')).toBe('Mon 10:37 PM')
  })
})

it('the default departure is the next whole hour on the US east coast, so it is ahead at any US origin', () => {
  // 23:05 UTC is 18:05 in New York (EST, UTC-5)
  expect(defaultDeparture(new Date('2026-12-06T23:05:00Z'))).toBe('2026-12-06T19:00')
  // 04:30 UTC is 23:30 the day before in New York: the next hour is midnight of the next day
  expect(defaultDeparture(new Date('2026-12-07T04:30:00Z'))).toBe('2026-12-07T00:00')
  // July: EDT, UTC-4
  expect(defaultDeparture(new Date('2026-07-01T12:00:00Z'))).toBe('2026-07-01T09:00')
})
