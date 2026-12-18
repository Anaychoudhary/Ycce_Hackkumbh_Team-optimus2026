import { useCallback, useEffect, useState } from 'react'
import ActionPanels from './components/ActionPanels.jsx'
import Icon from './components/Icon.jsx'
import InternalScanPanel from './components/InternalScanPanel.jsx'
import RubbleViewport from './components/RubbleViewport.jsx'
import { API_BASE_URL, api } from './services/api.js'

const initialData = {
  survivor: {
    detected: true,
    position_m: { x: 4.2, y: 3.1, z: 2.0 },
    confidence: 0.82,
    status: 'SURVIVOR_POSSIBLE',
  },
  structural: {
    block_id: 'B03',
    max_displacement_m: 0.067,
    threshold_m: 0.05,
    unstable: true,
  },
  shoring: {
    factor_of_safety: 2.1,
    target_factor_of_safety: 2.0,
    passes: true,
  },
  route: {
    found: true,
    distance_m: 8.5,
    risk: 'AMBER',
    path: [
      { x: 0, y: 0, z: 0 },
      { x: 2, y: 1, z: 0 },
      { x: 5, y: 4, z: 0 },
    ],
  },
}

const previewResponses = {
  analyze: initialData.survivor,
  simulateRemoval: initialData.structural,
  shoring: initialData.shoring,
  route: initialData.route,
}

function LogoMark() {
  return (
    <span className="logo-mark">
      <Icon name="layers" size={23} />
    </span>
  )
}

function Header({
  health,
  isChecking,
  apiError,
  onRetry,
  previewMock,
  setPreviewMock,
  diagnosticsOpen,
  setDiagnosticsOpen,
  activeView,
  setActiveView,
}) {
  const online = health?.status?.toLowerCase() === 'online'
  const statusText = isChecking
    ? 'CHECKING API'
    : online
      ? `ONLINE • v${health.version}`
      : 'OFFLINE • API'

  return (
    <header className="topbar">
      <div className="brand-group">
        <LogoMark />
        <span className="brand-name">SUB-SURFACE</span>
        <span className="simulation-pill">SIMULATION</span>
        <span className="offline-label">
          <Icon name="shield" size={16} />
          <span>OFFLINE MODE</span>
        </span>
      </div>

      <div className="header-controls">
        <nav className="view-tabs" aria-label="Dashboard views">
          <button
            className={`view-tab${activeView === 'dashboard' ? ' is-selected' : ''}`}
            type="button"
            aria-pressed={activeView === 'dashboard'}
            onClick={() => setActiveView('dashboard')}
          >
            OVERVIEW
          </button>
          <button
            className={`view-tab${activeView === 'internal-scan' ? ' is-selected' : ''}`}
            type="button"
            aria-pressed={activeView === 'internal-scan'}
            onClick={() => setActiveView('internal-scan')}
          >
            INTERNAL SCAN
          </button>
        </nav>
        <span className={`connection-pill${online ? ' is-online' : ' is-offline'}`} aria-live="polite">
          <span className="status-dot" />
          {statusText}
        </span>
        <button className="icon-button" type="button" onClick={onRetry} disabled={isChecking}>
          <Icon name="retry" size={18} />
          <span>Retry</span>
        </button>
        <div className="diagnostics-wrap">
          <button
            className={`icon-button${diagnosticsOpen ? ' is-active' : ''}`}
            type="button"
            aria-expanded={diagnosticsOpen}
            onClick={() => setDiagnosticsOpen((open) => !open)}
          >
            <Icon name="diagnostics" size={18} />
            <span>Diagnostics</span>
          </button>
          {diagnosticsOpen ? (
            <section className="diagnostics-popover" aria-label="Backend diagnostics">
              <div className="diagnostics-heading">
                <strong>CONNECTION DIAGNOSTICS</strong>
                <button
                  type="button"
                  className="plain-icon-button"
                  aria-label="Close diagnostics"
                  onClick={() => setDiagnosticsOpen(false)}
                >
                  <Icon name="close" size={18} />
                </button>
              </div>
              <div className="diagnostic-row">
                <span>API BASE URL</span>
                <code>{API_BASE_URL}</code>
              </div>
              <div className="diagnostic-row">
                <span>HEALTH CHECK</span>
                <strong>
                  {online
                    ? `${health.status} • ${health.version}`
                    : isChecking
                      ? 'CHECKING...'
                      : 'UNREACHABLE'}
                </strong>
              </div>
              {apiError ? <p className="diagnostic-error">{apiError}</p> : null}
            </section>
          ) : null}
        </div>
        <button
          className="preview-switch"
          type="button"
          role="switch"
          aria-checked={previewMock}
          onClick={() => setPreviewMock((enabled) => !enabled)}
        >
          <span>Preview Mock</span>
          <span className={`switch-track${previewMock ? ' switch-on' : ''}`}>
            <span className="switch-thumb" />
          </span>
        </button>
      </div>
    </header>
  )
}

function Notice({ notice, onDismiss }) {
  if (!notice) return null
  return (
    <div className={`notice notice-${notice.tone}`} role={notice.tone === 'error' ? 'alert' : 'status'}>
      <span className="notice-mark">
        <Icon name={notice.tone === 'error' ? 'unstable' : 'check'} size={17} />
      </span>
      <span>{notice.message}</span>
      <button type="button" className="plain-icon-button" onClick={onDismiss} aria-label="Dismiss message">
        <Icon name="close" size={17} />
      </button>
    </div>
  )
}

export default function App() {
  const [health, setHealth] = useState(null)
  const [apiError, setApiError] = useState('')
  const [isChecking, setIsChecking] = useState(true)
  const [previewMock, setPreviewMock] = useState(false)
  const [diagnosticsOpen, setDiagnosticsOpen] = useState(false)
  const [activeView, setActiveView] = useState('dashboard')
  const [data, setData] = useState(initialData)
  const [internalScan, setInternalScan] = useState(null)
  const [busyAction, setBusyAction] = useState(null)
  const [selectedBlock, setSelectedBlock] = useState('B03')
  const [notice, setNotice] = useState(null)

  const checkHealth = useCallback(async (showNotice = false) => {
    setIsChecking(true)
    try {
      const result = await api.health()
      setHealth(result)
      setApiError('')
      if (showNotice) {
        setNotice({ tone: 'success', message: `Backend connected · ${result.version}` })
      }
      return result
    } catch (error) {
      const message = error instanceof Error ? error.message : String(error)
      setHealth(null)
      setApiError(message)
      if (showNotice) {
        setNotice({ tone: 'error', message: `Backend health check failed: ${message}` })
      }
      return null
    } finally {
      setIsChecking(false)
    }
  }, [])

  useEffect(() => {
    checkHealth()
  }, [checkHealth])

  async function runAction(action) {
    if (busyAction !== null) return
    setNotice(null)

    if (previewMock) {
      const response = action === 'simulateRemoval'
        ? { ...previewResponses[action], block_id: selectedBlock }
        : previewResponses[action]
      applyResponse(action, response)
      setNotice({
        tone: 'success',
        message: 'Preview mock applied. No backend request was sent.',
      })
      return
    }

    setBusyAction(action)
    try {
      let response
      switch (action) {
        case 'analyze':
          response = await api.analyze()
          break
        case 'simulateRemoval':
          response = await api.simulateRemoval({ block_id: selectedBlock })
          break
        case 'shoring':
          response = await api.shoring({ block_id: selectedBlock })
          break
        case 'route':
          response = await api.route()
          break
        default:
          throw new Error(`Unknown dashboard action: ${action}`)
      }
      applyResponse(action, response)
      setApiError('')
      if (!health) {
        checkHealth(false)
      }
      setNotice({ tone: 'success', message: `${actionLabel(action)} completed.` })
    } catch (error) {
      const message = error instanceof Error ? error.message : String(error)
      if (error && typeof error === 'object' && (error.kind === 'network' || error.kind === 'timeout')) {
        setHealth(null)
        setApiError(message)
      }
      setNotice({ tone: 'error', message: `${actionLabel(action)} failed: ${message}` })
    } finally {
      setBusyAction(null)
    }
  }

  function applyResponse(action, response) {
    setData((current) => {
      switch (action) {
        case 'analyze':
          return { ...current, survivor: response }
        case 'simulateRemoval':
          return { ...current, structural: response }
        case 'shoring':
          return { ...current, shoring: response }
        case 'route':
          return { ...current, route: response }
        default:
          throw new Error(`Unknown dashboard response: ${action}`)
      }
    })
  }

  return (
    <div className="app-shell">
      <Header
        health={health}
        isChecking={isChecking}
        apiError={apiError}
        onRetry={() => checkHealth(true)}
        previewMock={previewMock}
        setPreviewMock={setPreviewMock}
        diagnosticsOpen={diagnosticsOpen}
        setDiagnosticsOpen={setDiagnosticsOpen}
        activeView={activeView}
        setActiveView={setActiveView}
      />
      <main className="dashboard-grid" hidden={activeView !== 'dashboard'}>
        <RubbleViewport
          survivor={data.survivor.position_m}
          route={data.route.path}
          displacement={data.structural.max_displacement_m}
          internalScan={internalScan}
        />
        <ActionPanels
          data={data}
          busyAction={busyAction}
          selectedBlock={selectedBlock}
          setSelectedBlock={setSelectedBlock}
          onAction={runAction}
        />
      </main>
      <main className="internal-scan-page" hidden={activeView !== 'internal-scan'}>
        <InternalScanPanel
          previewMock={previewMock}
          onScanResult={setInternalScan}
        />
      </main>
      <footer className="app-footer">
        Prototype simulation — not certified for field rescue.
      </footer>
      <Notice notice={notice} onDismiss={() => setNotice(null)} />
    </div>
  )
}

function actionLabel(action) {
  switch (action) {
    case 'analyze':
      return 'Signal analysis'
    case 'simulateRemoval':
      return 'Removal simulation'
    case 'shoring':
      return 'Shoring check'
    case 'route':
      return 'Route generation'
    default:
      return 'Dashboard action'
  }
}
