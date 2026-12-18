import test from 'node:test'
import assert from 'node:assert/strict'
import { API_BASE_URL, ApiError, api, formatValidationErrors } from './api.js'

function mockJsonResponse(status, body) {
  return {
    ok: status >= 200 && status < 300,
    status,
    text: async () => (body === null ? '' : JSON.stringify(body)),
  }
}

test('API_BASE_URL defaults to http://127.0.0.1:8000 without trailing slash', () => {
  assert.equal(API_BASE_URL, 'http://127.0.0.1:8000')
})

test('formatValidationErrors preserves Pydantic field locations and messages', () => {
  const result = formatValidationErrors([
    { loc: ['body', 'assumed_density_kg_m3'], msg: 'Input should be greater than 0', type: 'greater_than' },
    { loc: ['body', 'observations', 0, 'severity'], msg: 'Input should be less than or equal to 1', type: 'less_than_equal' },
  ])
  assert.equal(result.fields.length, 2)
  assert.equal(result.fields[0].field, 'assumed_density_kg_m3')
  assert.equal(result.fields[1].field, 'observations.0.severity')
  assert.match(result.summary, /assumed_density_kg_m3: Input should be greater than 0/)
})

test('api.health succeeds with valid JSON', async () => {
  const payload = { status: 'online', project: 'SUB-SURFACE', version: '0.1.0' }
  const res = await api.health({
    fetchImpl: async (url, init) => {
      assert.equal(url, 'http://127.0.0.1:8000/api/health')
      assert.equal(init.method, 'GET')
      return mockJsonResponse(200, payload)
    },
  })
  assert.deepEqual(res, payload)
})

test('api.getInternalScan requests the thresholded internal scan endpoint', async () => {
  const payload = {
    model_tag: 'SYNTHETIC TOMOGRAPHY MODEL',
    threshold_mps: 1200,
  }
  const result = await api.getInternalScan(1200, {
    fetchImpl: async (url, init) => {
      assert.equal(url, 'http://127.0.0.1:8000/api/internal-scan?threshold_mps=1200')
      assert.equal(init.method, 'GET')
      assert.equal(init.body, undefined)
      return mockJsonResponse(200, payload)
    },
  })

  assert.deepEqual(result, payload)
})

test('api.getInternalScan uses a clearly labeled mock only when Preview Mock is enabled', async () => {
  let fetchCalls = 0
  const mock = await api.getInternalScan(1600, {
    previewMock: true,
    fetchImpl: async () => {
      fetchCalls += 1
      return mockJsonResponse(500, null)
    },
  })

  assert.equal(fetchCalls, 0)
  assert.equal(mock.preview_mock, true)
  assert.match(mock.mock_label, /PREVIEW MOCK/)
  assert.equal(mock.estimated_velocity_mps.length, 8)
  assert.ok(mock.estimated_velocity_mps.every((row) => row.length === 8))

  await api.getInternalScan(1600, {
    fetchImpl: async () => {
      fetchCalls += 1
      return mockJsonResponse(200, { model_tag: 'live' })
    },
  })
  assert.equal(fetchCalls, 1)
})

test('api handles HTTP 400, 404, 422, 500, and network errors cleanly', async () => {
  await assert.rejects(
    () =>
      api.simulateRemoval(
        { block_id: '   ' },
        {
          fetchImpl: async () =>
            mockJsonResponse(400, { error: 'Request failed', detail: 'block_id must not be blank.' }),
        },
      ),
    (err) => err instanceof ApiError && err.status === 400 && err.kind === 'bad_request' && err.message.includes('block_id must not be blank'),
  )

  await assert.rejects(
    () =>
      api.getStructure('missing_scene', {
        fetchImpl: async () =>
          mockJsonResponse(404, { error: 'Request failed', detail: "Structure scene 'missing_scene' was not found." }),
      }),
    (err) => err instanceof ApiError && err.status === 404 && err.kind === 'not_found' && err.message.includes('missing_scene'),
  )

  await assert.rejects(
    () =>
      api.analyze(
        { signal_strength: 1.5 },
        {
          fetchImpl: async () =>
            mockJsonResponse(422, {
              error: 'Invalid request payload',
              detail: [{ loc: ['body', 'signal_strength'], msg: 'Input should be less than or equal to 1', type: 'less_than_equal' }],
            }),
        },
      ),
    (err) =>
      err instanceof ApiError &&
      err.status === 422 &&
      err.kind === 'validation' &&
      err.validationErrors.length === 1 &&
      err.validationErrors[0].field === 'signal_strength' &&
      err.message.includes('signal_strength'),
  )

  await assert.rejects(
    () =>
      api.health({
        fetchImpl: async () =>
          mockJsonResponse(500, { error: 'Internal server error', detail: 'Unexpected failure' }),
      }),
    (err) => err instanceof ApiError && err.status === 500 && err.kind === 'server' && err.message.includes('Unexpected failure'),
  )

  await assert.rejects(
    () =>
      api.health({
        fetchImpl: async () => {
          throw new TypeError('fetch failed')
        },
      }),
    (err) => err instanceof ApiError && err.status === 0 && err.kind === 'network' && err.message.includes('Cannot reach backend'),
  )
})
