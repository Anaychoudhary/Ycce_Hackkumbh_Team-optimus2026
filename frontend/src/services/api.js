/**
 * Backend contract adapter.
 * The field names below match backend/models.py and backend/routes.py.
 * Replace or confirm this single section against /openapi.json when the API is running.
 *
 * @typedef {{ x: number, y: number, z: number }} Point3D
 * @typedef {{ method: 'GET' | 'POST', path: string, payload?: object | null }} Endpoint
 * @typedef {{ status: string, project: string, version: string }} HealthResponse
 * @typedef {{ detected: boolean, position_m: Point3D, confidence: number, status: string }} AnalyzeResponse
 * @typedef {{ block_id: string, max_displacement_m: number, threshold_m: number, unstable: boolean }} SimulateRemovalResponse
 * @typedef {{ factor_of_safety: number, target_factor_of_safety: number, passes: boolean }} ShoringResponse
 * @typedef {{ found: boolean, distance_m: number, risk: 'GREEN' | 'AMBER' | 'RED', path: Point3D[] }} RouteResponse
 */

/** @type {{ health: Endpoint, analyze: Endpoint, simulateRemoval: Endpoint, shoring: Endpoint, route: Endpoint, localize: Endpoint }} */
export const API_ADAPTER = Object.freeze({
  health: {
    method: 'GET',
    path: '/api/health',
  },
  analyze: {
    method: 'POST',
    path: '/api/analyze',
    payload: {
      sensor_id: 'SENS-01',
      signal_strength: 0.85,
      notes: null,
    },
  },
  simulateRemoval: {
    method: 'POST',
    path: '/api/simulate-removal',
    payload: {
      block_id: 'B03',
    },
  },
  shoring: {
    method: 'POST',
    path: '/api/shoring',
    payload: {
      block_id: 'B03',
      prop_capacity_kn: 50,
      prop_count: 2,
    },
  },
  route: {
    method: 'POST',
    path: '/api/route',
    payload: {
      start: { x: 0, y: 0, z: 0 },
      goal: { x: 5, y: 4, z: 0 },
    },
  },
  localize: {
    method: 'POST',
    path: '/api/localize',
    payload: {
      scenario_id: 'scenario_a',
      apply_bandpass: true,
      bandpass_low_hz: 70,
      bandpass_high_hz: 220,
    },
  },
})

export const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000'
).replace(/\/+$/, '')

/**
 * @template T
 * @param {Endpoint} endpoint
 * @param {object | null} [payload]
 * @returns {Promise<T>}
 */
async function request(endpoint, payload = endpoint.payload ?? null) {
  const headers = payload === null ? undefined : { 'Content-Type': 'application/json' }
  const response = await fetch(`${API_BASE_URL}${endpoint.path}`, {
    method: endpoint.method,
    headers,
    body: payload === null ? undefined : JSON.stringify(payload),
    signal: AbortSignal.timeout(8000),
  })

  const responseText = await response.text()
  let data
  try {
    data = responseText ? JSON.parse(responseText) : null
  } catch {
    throw new Error(`Backend returned a non-JSON response (${response.status}).`)
  }

  if (!response.ok) {
    const detail =
      typeof data?.detail === 'string'
        ? data.detail
        : typeof data?.error === 'string'
          ? data.error
          : `HTTP ${response.status}`
    throw new Error(detail)
  }

  return /** @type {T} */ (data)
}

export const api = Object.freeze({
  /** @returns {Promise<HealthResponse>} */
  health: () => request(API_ADAPTER.health),
  /** @param {object} [payload] @returns {Promise<AnalyzeResponse>} */
  analyze: (payload) => request(API_ADAPTER.analyze, payload),
  /** @param {object} [payload] @returns {Promise<SimulateRemovalResponse>} */
  simulateRemoval: (payload) => request(API_ADAPTER.simulateRemoval, payload),
  /** @param {object} [payload] @returns {Promise<ShoringResponse>} */
  shoring: (payload) => request(API_ADAPTER.shoring, payload),
  /** @param {object} [payload] @returns {Promise<RouteResponse>} */
  route: (payload) => request(API_ADAPTER.route, payload),
  /** @param {object} [payload] */
  localize: (payload) => request(API_ADAPTER.localize, payload),
})
