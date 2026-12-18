import { useState } from 'react'
import { api } from '../services/api.js'

const THRESHOLD_MPS = 1600

function isVelocityGrid(grid) {
  return (
    Array.isArray(grid) &&
    grid.length === 8 &&
    grid.every(
      (row) =>
        Array.isArray(row) &&
        row.length === 8 &&
        row.every((value) => typeof value === 'number' && Number.isFinite(value)),
    )
  )
}

function formatMetric(value, digits) {
  return typeof value === 'number' && Number.isFinite(value)
    ? value.toFixed(digits)
    : '—'
}

export default function InternalScanPanel({ previewMock, onScanResult }) {
  const [scan, setScan] = useState(null)
  const [scanState, setScanState] = useState('not-run')
  const [error, setError] = useState('')

  async function runScan() {
    setScan(null)
    onScanResult?.(null)
    setError('')
    setScanState('loading')

    try {
      const result = await api.getInternalScan(THRESHOLD_MPS, { previewMock })
      if (!isVelocityGrid(result?.estimated_velocity_mps)) {
        throw new Error('Internal scan returned an invalid 8×8 velocity grid.')
      }
      setScan(result)
      onScanResult?.(result)
      setScanState('complete')
    } catch (scanError) {
      onScanResult?.(null)
      setError(scanError instanceof Error ? scanError.message : String(scanError))
      setScanState('error')
    }
  }

  const threshold = scan?.threshold_mps ?? THRESHOLD_MPS
  const voidCellCount = scan
    ? scan.estimated_velocity_mps.flat().filter((value) => value < threshold).length
    : 0
  const statusLabel = {
    'not-run': 'NOT RUN',
    loading: 'SCANNING',
    complete: 'COMPLETE',
    error: 'ERROR',
  }[scanState]

  return (
    <section className="internal-scan-panel" aria-labelledby="internal-scan-title">
      <header className="internal-scan-header">
        <div>
          <p className="scan-kicker">SUBSURFACE ANALYSIS</p>
          <h1 id="internal-scan-title">Internal Tomography Scan</h1>
          <p className="scan-description">
            Velocity reconstruction across an 8 × 8 internal slice.
          </p>
        </div>
        <span className={`scan-state scan-state-${scanState}`} role="status">
          <span className="scan-state-dot" />
          {statusLabel}
        </span>
      </header>

      <div className="scan-model-row">
        <span className="scan-model-badge">SYNTHETIC TOMOGRAPHY MODEL</span>
        {scan?.preview_mock ? (
          <span className="scan-mock-label">{scan.mock_label}</span>
        ) : null}
      </div>

      {error ? <p className="scan-error" role="alert">{error}</p> : null}

      <div className="scan-content">
        <div className="scan-heatmap-column">
          {scan ? (
            <div className="scan-heatmap" role="grid" aria-label="8 by 8 estimated velocity heatmap">
              {scan.estimated_velocity_mps.flatMap((row, rowIndex) =>
                row.map((value, columnIndex) => {
                  const isVoid = value < threshold
                  const material = isVoid ? 'slow internal void or loose rubble' : 'solid concrete'
                  return (
                    <div
                      className={`scan-cell ${isVoid ? 'scan-cell-void' : 'scan-cell-solid'}`}
                      key={`${rowIndex}-${columnIndex}`}
                      role="gridcell"
                      title={`${value} m/s`}
                      aria-label={`Row ${rowIndex + 1}, column ${columnIndex + 1}: ${value} m/s, ${material}`}
                    />
                  )
                }),
              )}
            </div>
          ) : (
            <div className="scan-empty-grid" aria-label="No scan has been run">
              <span>Run a scan to render the velocity grid.</span>
            </div>
          )}
          {scan ? (
            <div className="scan-legend" aria-label="Heatmap legend">
              <span><i className="scan-legend-swatch scan-cell-solid" />Solid concrete ≥ {threshold} m/s</span>
              <span><i className="scan-legend-swatch scan-cell-void" />Void / loose rubble &lt; {threshold} m/s</span>
            </div>
          ) : null}
        </div>

        <aside className="scan-readout" aria-label="Internal scan metrics">
          <div className="scan-metric">
            <span>RAY COUNT</span>
            <strong>{scan ? scan.ray_count : '—'}</strong>
          </div>
          <div className="scan-metric">
            <span>DETECTED VOID CELLS</span>
            <strong>{scan ? `${voidCellCount} / 64` : '—'}</strong>
          </div>
          <div className="scan-metric">
            <span>MEAN ABSOLUTE ERROR</span>
            <strong>{scan ? `${formatMetric(scan.evaluation?.mean_abs_error_mps, 1)} m/s` : '—'}</strong>
          </div>
          <div className="scan-metric">
            <span>VOID IoU</span>
            <strong>{scan ? formatMetric(scan.evaluation?.void_iou, 3) : '—'}</strong>
          </div>
          <p className="scan-threshold">Classification threshold: {threshold} m/s</p>
        </aside>
      </div>

      <button
        className="action-button scan-action-button"
        type="button"
        onClick={runScan}
        disabled={scanState === 'loading'}
        aria-busy={scanState === 'loading'}
      >
        {scanState === 'loading' ? <span className="button-spinner" aria-hidden="true" /> : null}
        {scanState === 'loading' ? 'SCANNING...' : 'SCAN INTERNAL SLICE'}
      </button>
    </section>
  )
}
