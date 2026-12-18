/**
 * Backend contract adapter and centralized HTTP client for SUB-SURFACE.
 * Field names match backend/models.py and backend/routes.py (Phases 1-6).
 *
 * @typedef {{ x: number, y: number, z: number }} Point3D
 * @typedef {{ method: 'GET' | 'POST', path: string, payload?: object | null }} Endpoint
 * @typedef {{ status: string, project: string, version: string }} HealthResponse
 * @typedef {{ detected: boolean, position_m: Point3D, confidence: number, status: string }} AnalyzeResponse
 * @typedef {{ block_id: string, max_displacement_m: number, threshold_m: number, unstable: boolean }} SimulateRemovalResponse
 * @typedef {{ factor_of_safety: number, target_factor_of_safety: number, passes: boolean }} ShoringResponse
 * @typedef {{ found: boolean, distance_m: number, risk: 'GREEN' | 'AMBER' | 'RED', path: Point3D[] }} RouteResponse
 * @typedef {{ field: string, message: string, type?: string }} ValidationFieldError
 */

const DEFAULT_TIMEOUT_MS = 8000
const INTERNAL_SCAN_PREVIEW_GRID = [
  [2800, 2800, 2800, 2800, 2800, 2800, 2800, 2800],
  [2800, 2800, 2800, 900, 900, 2800, 2800, 2800],
  [2800, 2800, 900, 900, 900, 900, 2800, 2800],
  [2800, 2800, 2800, 900, 900, 2800, 2800, 2800],
  [2800, 2800, 2800, 2800, 2800, 2800, 2800, 2800],
  [2800, 900, 900, 2800, 2800, 2800, 2800, 2800],
  [2800, 900, 900, 2800, 2800, 2800, 2800, 2800],
  [2800, 2800, 2800, 2800, 2800, 2800, 2800, 2800],
]

const rawBaseUrl =
  (typeof import.meta !== 'undefined' && import.meta.env?.VITE_API_BASE_URL) ||
  'http://127.0.0.1:8000'

export const API_BASE_URL = String(rawBaseUrl).replace(/\/+$/, '')

/**
 * Structured API error preserving HTTP status, error category, and Pydantic
 * field-level validation errors.
 */
export class ApiError extends Error {
  /**
   * @param {string} message
   * @param {{
   *   status?: number,
   *   kind?: 'network' | 'timeout' | 'validation' | 'not_found' | 'bad_request' | 'server' | 'http' | 'parse',
   *   detail?: unknown,
   *   validationErrors?: ValidationFieldError[],
   * }} [options]
   */
  constructor(message, options = {}) {
    super(message)
    this.name = 'ApiError'
    this.status = options.status ?? 0
    this.kind = options.kind ?? 'http'
    this.detail = options.detail ?? null
    this.validationErrors = options.validationErrors ?? []
  }
}

/**
 * Format Pydantic v2 error arrays (`[{ loc, msg, type }]`) into readable messages.
 *
 * @param {unknown} detail
 * @returns {{ summary: string, fields: ValidationFieldError[] }}
 */
export function formatValidationErrors(detail) {
  if (!Array.isArray(detail) || detail.length === 0) {
    return { summary: '', fields: [] }
  }

  const fields = detail.map((item) => {
    const rawLoc = Array.isArray(item?.loc) ? item.loc : []
    const cleanedLoc = rawLoc.filter((part) => part !== 'body')
    const field = cleanedLoc.length > 0 ? cleanedLoc.join('.') : 'request'
    const message = typeof item?.msg === 'string' ? item.msg : 'Invalid value'
    const type = typeof item?.type === 'string' ? item.type : undefined
    return { field, message, type }
  })

  const summary = fields.map((item) => `${item.field}: ${item.message}`).join('; ')
  return { summary, fields }
}

function classifyHttpError(status, data) {
  if (status === 422) {
    const { summary, fields } = formatValidationErrors(data?.detail)
    const prefix = typeof data?.error === 'string' ? data.error : 'Validation failed'
    const message = summary
      ? `${prefix} — ${summary}`
      : typeof data?.detail === 'string'
        ? data.detail
        : `${prefix} (HTTP 422)`
    return new ApiError(message, {
      status,
      kind: 'validation',
      detail: data?.detail ?? null,
      validationErrors: fields,
    })
  }

  const detailText =
    typeof data?.detail === 'string'
      ? data.detail
      : typeof data?.error === 'string'
        ? data.error
        : ''

  if (status === 400) {
    return new ApiError(detailText || 'Bad request (HTTP 400).', {
      status,
      kind: 'bad_request',
      detail: data?.detail ?? null,
    })
  }

  if (status === 404) {
    return new ApiError(detailText || 'Requested resource was not found (HTTP 404).', {
      status,
      kind: 'not_found',
      detail: data?.detail ?? null,
    })
  }

  if (status >= 500) {
    const serverDetail =
      typeof data?.detail === 'string' && data.detail
        ? `${data?.error || 'Internal server error'}: ${data.detail}`
        : detailText || `Internal server error (HTTP ${status}).`
    return new ApiError(serverDetail, {
      status,
      kind: 'server',
      detail: data?.detail ?? null,
    })
  }

  return new ApiError(detailText || `HTTP ${status}`, {
    status,
    kind: 'http',
    detail: data?.detail ?? null,
  })
}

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
  decoyTest: {
    method: 'POST',
    path: '/api/decoy-test',
    payload: {
      scenario_id: 'scenario_a',
      apply_bandpass: true,
      bandpass_low_hz: 70,
      bandpass_high_hz: 220,
    },
  },
  structureGenerate: {
    method: 'POST',
    path: '/api/structure/generate',
    payload: {
      preset: 'small_room',
      seed: 42,
      voxel_size_m: 0.25,
    },
  },
})

function requireSceneId(sceneId) {
  if (typeof sceneId !== 'string' || !sceneId.trim()) {
    throw new ApiError('scene_id is required.', {
      status: 400,
      kind: 'bad_request',
    })
  }
  return encodeURIComponent(sceneId.trim())
}

/**
 * Execute an HTTP request against the configured FastAPI backend.
 *
 * @template T
 * @param {Endpoint} endpoint
 * @param {object | null} [payload]
 * @param {{ fetchImpl?: typeof fetch, baseUrl?: string, timeoutMs?: number }} [options]
 * @returns {Promise<T>}
 */
export async function request(
  endpoint,
  payload = endpoint.payload ?? null,
  options = {},
) {
  const fetchFn = options.fetchImpl ?? globalThis.fetch
  const baseUrl = (options.baseUrl ?? API_BASE_URL).replace(/\/+$/, '')
  const timeoutMs = options.timeoutMs ?? DEFAULT_TIMEOUT_MS
  const headers = payload === null ? undefined : { 'Content-Type': 'application/json' }

  let response
  try {
    const signal =
      typeof AbortSignal !== 'undefined' && typeof AbortSignal.timeout === 'function'
        ? AbortSignal.timeout(timeoutMs)
        : undefined
    response = await fetchFn(`${baseUrl}${endpoint.path}`, {
      method: endpoint.method,
      headers,
      body: payload === null ? undefined : JSON.stringify(payload),
      signal,
    })
  } catch (error) {
    if (
      error &&
      typeof error === 'object' &&
      'name' in error &&
      (error.name === 'TimeoutError' || error.name === 'AbortError')
    ) {
      throw new ApiError(
        `Request to ${endpoint.path} timed out after ${timeoutMs} ms.`,
        { status: 0, kind: 'timeout', detail: error },
      )
    }
    const reason = error instanceof Error ? error.message : String(error)
    throw new ApiError(
      `Cannot reach backend at ${baseUrl}. Confirm FastAPI is running. (${reason})`,
      { status: 0, kind: 'network', detail: reason },
    )
  }

  const responseText = await response.text()
  let data = null
  if (responseText) {
    try {
      data = JSON.parse(responseText)
    } catch {
      throw new ApiError(
        `Backend returned a non-JSON response (HTTP ${response.status}).`,
        { status: response.status, kind: 'parse', detail: responseText },
      )
    }
  }

  if (!response.ok) {
    throw classifyHttpError(response.status, data)
  }

  return /** @type {T} */ (data)
}

export const api = Object.freeze({
  /** @returns {Promise<HealthResponse>} */
  health: (options) => request(API_ADAPTER.health, null, options),
  /** @param {object} [payload] @returns {Promise<AnalyzeResponse>} */
  analyze: (payload, options) => request(API_ADAPTER.analyze, payload, options),
  /** @param {object} [payload] @returns {Promise<SimulateRemovalResponse>} */
  simulateRemoval: (payload, options) =>
    request(API_ADAPTER.simulateRemoval, payload, options),
  /** @param {object} [payload] @returns {Promise<ShoringResponse>} */
  shoring: (payload, options) => request(API_ADAPTER.shoring, payload, options),
  /** @param {object} [payload] @returns {Promise<RouteResponse>} */
  route: (payload, options) => request(API_ADAPTER.route, payload, options),
  /** @param {object} [payload] */
  localize: (payload, options) => request(API_ADAPTER.localize, payload, options),
  /** @param {object} [payload] */
  decoyTest: (payload, options) => request(API_ADAPTER.decoyTest, payload, options),
  /** @param {number} [thresholdMps] @param {{ previewMock?: boolean, fetchImpl?: typeof fetch }} [options] */
  getInternalScan: (thresholdMps = 1600, options = {}) => {
    if (options.previewMock === true) {
      return Promise.resolve({
        model_tag: 'SYNTHETIC TOMOGRAPHY MODEL',
        preview_mock: true,
        mock_label: 'PREVIEW MOCK — GENERATED LOCALLY; NO BACKEND REQUEST SENT',
        threshold_mps: thresholdMps,
        grid_size: 8,
        ray_count: 216,
        estimated_velocity_mps: INTERNAL_SCAN_PREVIEW_GRID,
        evaluation: {
          mean_abs_error_mps: 72.4,
          void_iou: 0.81,
        },
        route: { found: true },
      })
    }

    return request(
      {
        method: 'GET',
        path: `/api/internal-scan?threshold_mps=${encodeURIComponent(thresholdMps)}`,
      },
      null,
      options,
    )
  },
  /** @param {object} [payload] */
  generateStructure: (payload, options) =>
    request(API_ADAPTER.structureGenerate, payload, options),
  /** @param {string} sceneId */
  getStructure: (sceneId, options) =>
    request({ method: 'GET', path: `/api/structure/${requireSceneId(sceneId)}` }, null, options),
  /** @param {string} sceneId */
  getStructureVoids: (sceneId, options) =>
    request(
      { method: 'GET', path: `/api/structure/${requireSceneId(sceneId)}/voids` },
      null,
      options,
    ),
  /** @param {string} sceneId @param {object} payload */
  applyDefects: (sceneId, payload, options) =>
    request(
      { method: 'POST', path: `/api/structure/${requireSceneId(sceneId)}/defects` },
      payload,
      options,
    ),
  /** @param {string} sceneId @param {object | null} [payload] */
  analyzeStructureStability: (sceneId, payload = null, options) =>
    request(
      { method: 'POST', path: `/api/structure/${requireSceneId(sceneId)}/stability` },
      payload,
      options,
    ),
})
