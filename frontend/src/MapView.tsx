import { decode } from '@here/flexpolyline'
import { LngLatBounds, Map, Popup, setWorkerUrl, type ExpressionSpecification, type GeoJSONSource, type MapLayerMouseEvent } from 'maplibre-gl'
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url'
import { useEffect, useRef, useState } from 'react'
import { LEVEL_COLORS, LEVEL_LABELS, routeName, type Plan } from './trip'

setWorkerUrl(workerUrl) // MapLibre 6 ships its worker as a separate module; Vite bundles it and gives its URL

const STYLE = 'https://tiles.openfreemap.org/styles/positron' // nearly colorless: only routes and weather carry color
const RECOMMENDED = '#0f6b45'
const OTHER = '#7d8388'
const EMPTY = { type: 'FeatureCollection', features: [] } as GeoJSON.FeatureCollection

interface Props {
  plan: Plan | null
  selected: number
  hour: number
  padding: { top: number; bottom: number; left: number; right: number }
  formatTime: (utc: string) => string // origin wall clock
  onSelect: (index: number) => void
}

function routeLines(plan: Plan): GeoJSON.FeatureCollection {
  return {
    type: 'FeatureCollection',
    features: plan.routes.map((route, index) => ({
      type: 'Feature',
      properties: { index },
      geometry: { type: 'LineString', coordinates: decode(route.polyline).polyline.map(([lat, lon]) => [lon, lat]) },
    })),
  }
}

function checkpointPoints(plan: Plan, index: number): GeoJSON.FeatureCollection {
  return {
    type: 'FeatureCollection',
    features: plan.routes[index].checkpoints.map((c) => ({
      type: 'Feature',
      properties: { ...c },
      geometry: { type: 'Point', coordinates: [c.lon, c.lat] },
    })),
  }
}

export default function MapView({ plan, selected, hour, padding, formatTime, onSelect }: Props) {
  const container = useRef<HTMLDivElement>(null)
  const mapRef = useRef<Map | null>(null)
  const [ready, setReady] = useState(false)
  const handlers = useRef({ onSelect, formatTime }) // read by map events registered once
  handlers.current = { onSelect, formatTime }

  useEffect(() => {
    const map = new Map({
      container: container.current!,
      style: STYLE,
      bounds: [-125, 24, -66, 50], // contiguous United States
      attributionControl: { compact: true },
    })
    mapRef.current = map
    map.on('load', () => {
      map.addSource('heat', { type: 'geojson', data: EMPTY })
      map.addSource('routes', { type: 'geojson', data: EMPTY })
      map.addSource('checkpoints', { type: 'geojson', data: EMPTY })
      const [, moderate, high, severe, noTravel] = LEVEL_COLORS
      map.addLayer({
        id: 'heat',
        type: 'heatmap',
        source: 'heat',
        paint: {
          'heatmap-weight': ['/', ['get', 'h0'], 4], // Low is 0: calm weather paints nothing
          // Doubles per zoom level, so a cell keeps covering the same ground (about 1.2°, ~80 mi) at any zoom:
          // the corridor's weather, not just the road's.
          'heatmap-radius': ['interpolate', ['exponential', 2], ['zoom'], 3, 18, 10, 2304],
          'heatmap-intensity': 0.35,
          'heatmap-opacity': 0.8,
          'heatmap-color': ['interpolate', ['linear'], ['heatmap-density'],
            0, 'rgba(0,0,0,0)', 0.12, 'rgba(242,194,48,0.3)', 0.3, moderate, 0.55, high, 0.8, severe, 1, noTravel],
        },
      })
      map.addLayer({
        id: 'routes-casing',
        type: 'line',
        source: 'routes',
        layout: { 'line-join': 'round', 'line-cap': 'round' },
        paint: { 'line-color': '#ffffff', 'line-width': 9 },
      })
      map.addLayer({
        id: 'routes',
        type: 'line',
        source: 'routes',
        layout: { 'line-join': 'round', 'line-cap': 'round' },
        paint: { 'line-color': OTHER, 'line-width': 3 },
      })
      map.addLayer({
        id: 'checkpoints',
        type: 'circle',
        source: 'checkpoints',
        paint: {
          'circle-radius': ['interpolate', ['linear'], ['zoom'], 4, 4, 10, 7],
          'circle-color': ['match', ['get', 'level'], 1, moderate, 2, high, 3, severe, 4, noTravel, '#ffffff'],
          'circle-stroke-color': ['case', ['==', ['get', 'level'], 0], RECOMMENDED, '#111111'],
          'circle-stroke-width': 2,
        },
      })
      for (const layer of ['routes', 'checkpoints']) {
        map.on('mouseenter', layer, () => (map.getCanvas().style.cursor = 'pointer'))
        map.on('mouseleave', layer, () => (map.getCanvas().style.cursor = ''))
      }
      map.on('click', 'routes', (event: MapLayerMouseEvent) => {
        if (map.queryRenderedFeatures(event.point, { layers: ['checkpoints'] }).length) return
        handlers.current.onSelect(event.features![0].properties.index)
      })
      map.on('click', 'checkpoints', (event: MapLayerMouseEvent) => {
        const c = event.features![0].properties
        new Popup({ closeButton: true, maxWidth: '260px' })
          .setLngLat(event.lngLat)
          .setHTML(
            `<strong>Mile ${Math.round(c.mile)} · ${LEVEL_LABELS[c.level]}</strong><br>` +
              `ETA ${handlers.current.formatTime(c.eta)} (origin time)<br>` +
              `Wind ${c.wind_mph} mph · Rain ${c.rain_in} in/h · Snow ${c.snow_in} in/h`,
          )
          .addTo(map)
      })
      setReady(true)
    })
    return () => map.remove()
  }, [])

  // A new plan: send its data once and frame it.
  useEffect(() => {
    const map = mapRef.current
    if (!map || !ready) return
    ;(map.getSource('heat') as GeoJSONSource).setData(plan ? plan.heatmap : EMPTY)
    ;(map.getSource('routes') as GeoJSONSource).setData(plan ? routeLines(plan) : EMPTY)
    if (!plan) return
    const bounds = new LngLatBounds()
    plan.routes.forEach((route) => route.checkpoints.forEach((c) => bounds.extend([c.lon, c.lat])))
    map.fitBounds(bounds, { padding, duration: 800 })
    // padding is read but not a dependency: the layout changing must not refit the map
  }, [plan, ready])

  // A route picked: its checkpoints, and the line styles.
  useEffect(() => {
    const map = mapRef.current
    if (!map || !ready || !plan) return
    ;(map.getSource('checkpoints') as GeoJSONSource).setData(checkpointPoints(plan, selected))
    const isRecommended: ExpressionSpecification = ['==', ['get', 'index'], plan.recommended]
    const isSelected: ExpressionSpecification = ['==', ['get', 'index'], selected]
    map.setPaintProperty('routes', 'line-color', ['case', isRecommended, RECOMMENDED, OTHER])
    map.setPaintProperty('routes', 'line-width', ['case', isRecommended, 6, isSelected, 4.5, 3])
    map.setPaintProperty('routes-casing', 'line-width', ['case', ['any', isRecommended, isSelected], 10, 6])
    map.setLayoutProperty('routes', 'line-sort-key', ['case', isRecommended, 2, isSelected, 1, 0])
    map.setLayoutProperty('routes-casing', 'line-sort-key', ['case', isRecommended, 2, isSelected, 1, 0])
  }, [plan, selected, ready])

  // The slider: only which property the heatmap reads changes. No data is sent again, no network.
  useEffect(() => {
    const map = mapRef.current
    if (!map || !ready) return
    map.setPaintProperty('heat', 'heatmap-weight', ['/', ['get', `h${hour}`], 4])
  }, [hour, ready])

  return <div ref={container} className="map" role="region" aria-label={plan ? `Map of ${plan.routes.length} routes, ${routeName(plan.recommended)} recommended` : 'Map'} />
}
