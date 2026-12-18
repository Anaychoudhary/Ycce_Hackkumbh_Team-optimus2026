import Icon from './Icon.jsx'

function PanelHeading({ icon, title, status, tone }) {
  return (
    <div className="panel-heading">
      <div className="panel-title">
        <span className={`panel-icon icon-${tone}`}><Icon name={icon} size={19} /></span>
        <h2>{title}</h2>
      </div>
      <span className={`status-badge status-${tone}`}>
        <span className="status-dot" />
        {status}
      </span>
    </div>
  )
}

function ActionButton({ children, onClick, busy, disabled, className = '' }) {
  return (
    <button
      className={`action-button ${className}`}
      type="button"
      onClick={onClick}
      disabled={disabled}
      aria-busy={busy}
    >
      {busy ? <span className="button-spinner" aria-hidden="true" /> : null}
      {children}
    </button>
  )
}

function Coordinate({ axis, value }) {
  return (
    <div className="coordinate-box">
      <span className="coordinate-axis">{axis}</span>
      <strong>{Number(value).toFixed(1)} m</strong>
    </div>
  )
}

function SurvivorPanel({ data, busy, disabled, onAnalyze }) {
  const confidence = Math.round(data.confidence * 100)

  return (
    <section className="action-panel survivor-panel">
      <PanelHeading
        icon="pulse"
        title="Survivor Localization"
        status={data.status}
        tone="amber"
      />
      <div className="coordinate-grid" aria-label="Survivor coordinates">
        <Coordinate axis="X" value={data.position_m.x} />
        <Coordinate axis="Y" value={data.position_m.y} />
        <Coordinate axis="Z" value={data.position_m.z} />
      </div>
      <div className="confidence-row">
        <div className="confidence-block">
          <div className="meter-caption">
            <span>CONFIDENCE</span>
            <strong>{confidence}%</strong>
          </div>
          <div
            className="confidence-meter"
            role="progressbar"
            aria-label="Survivor confidence"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={confidence}
          >
            <span style={{ width: `${confidence}%` }} />
          </div>
        </div>
        <div className="depth-diagram" aria-label={`Depth ${data.position_m.z.toFixed(1)} meters`}>
          <span className="depth-surface" />
          <span className="depth-line" />
          <span className="depth-marker" />
          <span className="depth-value">Z: {data.position_m.z.toFixed(1)} m</span>
        </div>
      </div>
      <ActionButton onClick={onAnalyze} busy={busy} disabled={disabled}>
        ANALYZE SIGNAL
      </ActionButton>
    </section>
  )
}

function ShiftSchematic() {
  return (
    <svg className="shift-schematic" viewBox="0 0 86 42" role="img" aria-label="Block shift schematic">
      <path d="M5 34h76" stroke="#435363" strokeWidth="1.5" />
      <rect x="11" y="12" width="23" height="19" fill="#657382" stroke="#263442" />
      <rect x="52" y="17" width="23" height="14" fill="#EF4444" stroke="#7D3036" />
      <path d="M43 9v14m-4-4 4 4 4-4" fill="none" stroke="#EF4444" strokeWidth="1.7" />
    </svg>
  )
}

function StructuralPanel({ data, block, setBlock, busy, disabled, onSimulate }) {
  const maximum = Math.max(0.08, data.max_displacement_m * 1.2)
  const fill = Math.min(100, (data.max_displacement_m / maximum) * 100)
  const threshold = Math.min(100, (data.threshold_m / maximum) * 100)

  return (
    <section className="action-panel structural-panel">
      <PanelHeading
        icon="unstable"
        title="Structural Stability"
        status={data.unstable ? 'UNSTABLE' : 'STABLE'}
        tone={data.unstable ? 'red' : 'green'}
      />
      <div className="structural-control-row">
        <label className="visually-hidden" htmlFor="block-select">Select block</label>
        <select
          id="block-select"
          value={block}
          onChange={(event) => setBlock(event.target.value)}
        >
          {Array.from({ length: 10 }, (_, index) => `B${String(index + 1).padStart(2, '0')}`).map((id) => (
            <option value={id} key={id}>Block {id}</option>
          ))}
        </select>
        <ActionButton
          onClick={onSimulate}
          busy={busy}
          disabled={disabled}
          className="secondary-button"
        >
          SIMULATE REMOVAL
        </ActionButton>
      </div>
      <div className="displacement-readout">
        <div className="ruler-copy">
          <div className="ruler-labels">
            <span>DISPLACEMENT / THRESHOLD</span>
            <strong>{data.max_displacement_m.toFixed(3)} m / {data.threshold_m.toFixed(2)} m</strong>
          </div>
          <div className="displacement-ruler">
            <span className="ruler-fill" style={{ width: `${fill}%` }} />
            <span className="threshold-tick" style={{ left: `${threshold}%` }} />
          </div>
          <div className="ruler-scale">
            <span>0 m</span>
            <span>0.05 m threshold</span>
            <span>{maximum.toFixed(2)} m</span>
          </div>
        </div>
        <ShiftSchematic />
      </div>
    </section>
  )
}

function ShoringScale({ value, target }) {
  const maximum = 3
  const fill = Math.min(100, (value / maximum) * 100)
  const targetPosition = (target / maximum) * 100

  return (
    <div className="shoring-scale">
      <div className="shoring-track" role="img" aria-label={`Factor of safety ${value}, target ${target}`}>
        <span className="shoring-fill" style={{ width: `${fill}%` }} />
        <span className="shoring-target-tick" style={{ left: `${targetPosition}%` }} />
        {[0, 1, 2, 3].map((tick) => (
          <span
            key={tick}
            className="scale-tick"
            style={{ left: `${(tick / maximum) * 100}%` }}
          />
        ))}
      </div>
      <div className="shoring-scale-labels">
        {[0, 1, 2, 3].map((tick) => <span key={tick}>{tick.toFixed(1)}</span>)}
      </div>
    </div>
  )
}

function LoadIcon() {
  return (
    <svg className="load-icon" viewBox="0 0 48 48" role="img" aria-label="200 kilogram load on support prop">
      <path d="M24 7v11m-5-5 5 5 5-5" fill="none" stroke="#22C55E" strokeWidth="2" />
      <rect x="15" y="20" width="18" height="10" fill="#263442" stroke="#697786" />
      <path d="M24 30v12m-12 0h24m-20-4 4 4m12-4-4 4" fill="none" stroke="#22C55E" strokeWidth="2" />
      <text x="24" y="28" textAnchor="middle">200</text>
    </svg>
  )
}

function ShoringPanel({ data, busy, disabled, onCheck }) {
  return (
    <section className="action-panel shoring-panel">
      <PanelHeading
        icon="support"
        title="Shoring Check"
        status={data.passes ? 'PASS' : 'FAIL'}
        tone={data.passes ? 'green' : 'red'}
      />
      <div className="shoring-metrics">
        <div className="metric-pair">
          <div>
            <span>FoS</span>
            <strong>{data.factor_of_safety.toFixed(1)}</strong>
          </div>
          <span className="metric-divider" />
          <div>
            <span>Target</span>
            <strong>{data.target_factor_of_safety.toFixed(1)}</strong>
          </div>
        </div>
        <div className="load-readout">
          <LoadIcon />
          <strong>200 kg</strong>
        </div>
      </div>
      <ShoringScale
        value={data.factor_of_safety}
        target={data.target_factor_of_safety}
      />
      <ActionButton onClick={onCheck} busy={busy} disabled={disabled}>
        CHECK SHORING
      </ActionButton>
    </section>
  )
}

function RouteMap({ path }) {
  const coordinates = path.map((point) => `${12 + point.x * 12.5},${90 - point.y * 10}`).join(' ')
  const start = path[0] ?? { x: 0, y: 0 }
  const waypoint = path[1] ?? { x: 2, y: 1 }
  const target = path[path.length - 1] ?? { x: 5, y: 4 }
  const pointPosition = (point) => ({
    cx: 12 + point.x * 12.5,
    cy: 90 - point.y * 10,
  })

  return (
    <svg className="route-map" viewBox="0 0 128 100" role="img" aria-label="Top-down rescue route map">
      <g className="map-grid">
        {Array.from({ length: 8 }, (_, index) => (
          <g key={index}>
            <path d={`M${12 + index * 16} 10v80`} />
            <path d={`M12 ${10 + index * 11.4}h112`} />
          </g>
        ))}
      </g>
      <polyline points={coordinates} fill="none" stroke="#F59E0B" strokeWidth="3" strokeLinejoin="round" />
      <circle {...pointPosition(start)} r="5" fill="#22D3EE" stroke="#0B1118" strokeWidth="2" />
      <circle {...pointPosition(waypoint)} r="4" fill="#F59E0B" stroke="#0B1118" strokeWidth="2" />
      <circle {...pointPosition(target)} r="5" fill="#F59E0B" stroke="#F5D38C" strokeWidth="1.5" />
    </svg>
  )
}

function RescuePanel({ data, busy, disabled, onGenerate }) {
  const path = data.path
  const routeFound = data.found

  return (
    <section className="action-panel rescue-panel">
      <PanelHeading
        icon="route"
        title="Rescue Route"
        status={data.risk}
        tone={data.risk === 'GREEN' ? 'green' : data.risk === 'RED' ? 'red' : 'amber'}
      />
      <div className="rescue-content">
        <div className="route-details">
          <div className="route-result">
            <strong className={routeFound ? 'route-yes' : 'route-no'}>
              {routeFound ? 'YES' : 'NO'}
            </strong>
            <span>{data.distance_m.toFixed(1)} m</span>
          </div>
          <div className="waypoint-strip" aria-label="Rescue route waypoints">
            {path.map((point, index) => (
              <span className="waypoint-group" key={`${point.x}-${point.y}-${point.z}`}>
                <span className={`waypoint-pill${index === 0 ? ' waypoint-entry' : ''}`}>
                  ({point.x},{point.y},{point.z})
                </span>
                {index < path.length - 1 ? <span className="waypoint-arrow" aria-hidden="true">→</span> : null}
              </span>
            ))}
          </div>
        </div>
        <RouteMap path={path} />
      </div>
      <ActionButton onClick={onGenerate} busy={busy} disabled={disabled}>
        GENERATE ROUTE
      </ActionButton>
    </section>
  )
}

export default function ActionPanels({
  data,
  busyAction,
  selectedBlock,
  setSelectedBlock,
  onAction,
}) {
  const disabled = busyAction !== null

  return (
    <aside className="action-panels" aria-label="Rescue analysis actions">
      <SurvivorPanel
        data={data.survivor}
        busy={busyAction === 'analyze'}
        disabled={disabled}
        onAnalyze={() => onAction('analyze')}
      />
      <StructuralPanel
        data={data.structural}
        block={selectedBlock}
        setBlock={setSelectedBlock}
        busy={busyAction === 'simulateRemoval'}
        disabled={disabled}
        onSimulate={() => onAction('simulateRemoval')}
      />
      <ShoringPanel
        data={data.shoring}
        busy={busyAction === 'shoring'}
        disabled={disabled}
        onCheck={() => onAction('shoring')}
      />
      <RescuePanel
        data={data.route}
        busy={busyAction === 'route'}
        disabled={disabled}
        onGenerate={() => onAction('route')}
      />
    </aside>
  )
}
