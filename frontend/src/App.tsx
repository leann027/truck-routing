import { useEffect, useMemo, useRef, useState, type FormEvent } from 'react'
import { planTrip, type TripRequest } from './api'
import MapView from './MapView'
import {
  LEVEL_COLORS,
  LEVEL_LABELS,
  LEVELS,
  SLIDER_HOURS,
  averageLevel,
  formatDuration,
  formatMiles,
  originClock,
  recommendationReason,
  riskyMiles,
  routeName,
  totalMiles,
  worstLevelByHour,
  type Plan,
} from './trip'

const PHONE = '(max-width: 759px)'

/** Tomorrow 08:00 as a datetime-local value: in the future at the origin whatever its time zone. */
function tomorrowMorning() {
  const d = new Date(Date.now() + 86_400_000)
  d.setHours(8, 0, 0, 0)
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:00`
}

function usePhone() {
  const [phone, setPhone] = useState(() => matchMedia(PHONE).matches)
  useEffect(() => {
    const query = matchMedia(PHONE)
    const update = () => setPhone(query.matches)
    query.addEventListener('change', update)
    return () => query.removeEventListener('change', update)
  }, [])
  return phone
}

export default function App() {
  const [trip, setTrip] = useState<TripRequest>({
    origin: 'Chicago, IL',
    destination: 'Denver, CO',
    departure: tomorrowMorning(),
    load_lb: 35_000,
    interval_mi: 25,
  })
  const [plan, setPlan] = useState<Plan | null>(null)
  const [planned, setPlanned] = useState<TripRequest | null>(null) // the trip the shown plan answers
  const [editing, setEditing] = useState(true)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [selected, setSelected] = useState(0)
  const [hour, setHour] = useState(0)
  const [routesOpen, setRoutesOpen] = useState(false)
  const pending = useRef<AbortController | null>(null)
  const phone = usePhone()

  const worst = useMemo(() => (plan ? worstLevelByHour(plan) : []), [plan])
  const clock = useMemo(() => (plan && planned ? originClock(plan, planned.departure) : () => ''), [plan, planned])

  async function submit(event: FormEvent) {
    event.preventDefault()
    pending.current?.abort()
    const controller = new AbortController()
    pending.current = controller
    setLoading(true)
    setError('')
    try {
      const result = await planTrip(trip, controller.signal)
      setPlan(result)
      setPlanned(trip)
      setSelected(result.recommended)
      setHour(0)
      setEditing(false)
      setRoutesOpen(false)
    } catch (err) {
      if (!controller.signal.aborted) setError((err as Error).message)
    } finally {
      if (pending.current === controller) setLoading(false)
    }
  }

  const padding = phone
    ? { top: 80, bottom: editing ? 80 : 330, left: 24, right: 24 }
    : { top: 48, bottom: 48, left: 440, right: 48 }

  const hourLabel = plan ? clock(new Date(plan.routes[0].checkpoints[0].eta).getTime() + hour * 3_600_000) : ''

  return (
    <div className="app">
      <MapView plan={plan} selected={selected} hour={hour} padding={padding} formatTime={clock} onSelect={setSelected} />

      {planned && !editing && (
        <div className="card trip">
          <div>
            <strong>
              {planned.origin} → {planned.destination}
            </strong>
            <small>
              {new Date(planned.departure).toLocaleString('en-US', { dateStyle: 'medium', timeStyle: 'short' })} ·{' '}
              {planned.load_lb.toLocaleString('en-US')} lb · every {planned.interval_mi} mi
            </small>
          </div>
          <button type="button" className="ghost" onClick={() => setEditing(true)}>
            Edit
          </button>
        </div>
      )}

      <aside className={`side${editing || !plan ? ' editing' : ''}${routesOpen ? ' open' : ''}`} aria-label="Trip">
        {(editing || !plan) && (
          <form className="card form" onSubmit={submit}>
            <h1>Find the safest route</h1>
            <label>
              Origin
              <input required maxLength={200} value={trip.origin} onChange={(e) => setTrip({ ...trip, origin: e.target.value })} />
            </label>
            <label>
              Destination
              <input required maxLength={200} value={trip.destination} onChange={(e) => setTrip({ ...trip, destination: e.target.value })} />
            </label>
            <label>
              Departure (local time at origin)
              <input type="datetime-local" required value={trip.departure} onChange={(e) => setTrip({ ...trip, departure: e.target.value })} />
            </label>
            <div className="row">
              <label>
                Load (lb)
                <input
                  type="number"
                  required
                  min={0}
                  max={80_000}
                  step={500}
                  value={trip.load_lb}
                  onChange={(e) => setTrip({ ...trip, load_lb: e.target.valueAsNumber })}
                />
              </label>
              <label>
                Check weather every
                <select value={trip.interval_mi} onChange={(e) => setTrip({ ...trip, interval_mi: Number(e.target.value) as 10 | 25 | 50 })}>
                  <option value={10}>10 mi</option>
                  <option value={25}>25 mi</option>
                  <option value={50}>50 mi</option>
                </select>
              </label>
            </div>
            <div className="actions">
              <button type="submit" className="primary" disabled={loading}>
                {loading ? 'Checking…' : 'Plan routes'}
              </button>
              {plan && (
                <button type="button" className="ghost" onClick={() => setEditing(false)} disabled={loading}>
                  Cancel
                </button>
              )}
            </div>
          </form>
        )}

        <div aria-live="polite">
          {loading && (
            <div className="sign loading">
              <div className="take">Please wait</div>
              <p>Checking the weather along 3 routes at the hour you will reach each point…</p>
              <div className="progress" />
            </div>
          )}
          {error && !loading && (
            <div className="card warning" role="alert">
              <strong>Could not plan this trip</strong>
              <p>{error}</p>
            </div>
          )}
        </div>

        {plan && !editing && !loading && (
          <>
            <div className="card hours hours-in">
              <HourSlider hour={hour} setHour={setHour} label={hourLabel} calm={worst[hour] === 0} />
            </div>

            <div className="sign">
              <div className="take">Safest route</div>
              <h2>Take {routeName(plan.recommended)}</h2>
              <p>{recommendationReason(plan)}</p>
              <div className="facts">
                <span>{formatDuration(plan.routes[plan.recommended].duration_s)}</span>
                <span>{formatMiles(totalMiles(plan.routes[plan.recommended]))}</span>
              </div>
            </div>

            {plan.postpone && (
              <div className="card caution" role="status">
                <strong>Consider leaving later</strong>
                <p>Every route crosses No Travel weather. Move the slider to see when it clears, then change the departure.</p>
              </div>
            )}
            {plan.routes.length < 3 && (
              <div className="card caution" role="status">
                <p>
                  Only {plan.routes.length} route{plan.routes.length === 1 ? '' : 's'} found for this trip.
                </p>
              </div>
            )}

            <button type="button" className="more ghost" aria-expanded={routesOpen} onClick={() => setRoutesOpen(!routesOpen)}>
              {routesOpen ? 'Hide routes ▾' : `Compare ${plan.routes.length} routes ▴`}
            </button>

            <div className="card routes" role="list" aria-label="Routes">
              {plan.routes.map((route, index) => (
                <button
                  type="button"
                  role="listitem"
                  key={index}
                  className="route"
                  aria-pressed={index === selected}
                  onClick={() => setSelected(index)}
                >
                  <span className={`shield${index === plan.recommended ? ' best' : ''}`}>{'ABC'[index]}</span>
                  <span className="name">
                    <b>{routeName(index)}</b>
                    {index === plan.recommended && <em> · Recommended</em>}
                    <span className="meta">
                      {formatDuration(route.duration_s)} · {formatMiles(totalMiles(route))}
                      {riskyMiles(route) > 0 && ` · ${formatMiles(riskyMiles(route))} high risk`}
                    </span>
                  </span>
                  <span
                    className="diamond"
                    style={{ background: LEVEL_COLORS[averageLevel(route)] }}
                    title={`Average risk: ${LEVEL_LABELS[averageLevel(route)]}`}
                  >
                    <span>{LEVEL_LABELS[averageLevel(route)][0]}</span>
                  </span>
                  <span className="bar" aria-label={LEVELS.map((l, i) => `${LEVEL_LABELS[i]} ${formatMiles(route.miles_by_level[l])}`).join(', ')}>
                    {LEVELS.map((level, i) => (
                      <i key={level} style={{ flexGrow: route.miles_by_level[level], background: LEVEL_COLORS[i] }} />
                    ))}
                  </span>
                </button>
              ))}
              <p className="hint">Tap a route to see its checkpoints. Tap a checkpoint for its ETA and weather.</p>
            </div>
          </>
        )}
      </aside>

      {plan && !editing && !loading && (
        <div className="card hours hours-out">
          <HourSlider hour={hour} setHour={setHour} label={hourLabel} calm={worst[hour] === 0} />
        </div>
      )}
    </div>
  )
}

function HourSlider({ hour, setHour, label, calm }: { hour: number; setHour: (h: number) => void; label: string; calm: boolean }) {
  return (
    <label className="slider">
      <span>
        Weather in <b>+{hour} h</b> <small>{label}</small>
      </span>
      <input type="range" min={0} max={SLIDER_HOURS} value={hour} onChange={(e) => setHour(e.target.valueAsNumber)} />
      <span className="legend">
        {calm ? (
          'No risky weather along the corridor at this hour.'
        ) : (
          LEVEL_LABELS.slice(1).map((name, i) => (
            <span key={name}>
              <i style={{ background: LEVEL_COLORS[i + 1] }} />
              {name}
            </span>
          ))
        )}
      </span>
    </label>
  )
}
