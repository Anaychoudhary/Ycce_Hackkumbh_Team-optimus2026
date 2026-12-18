import { useEffect, useState } from 'react'
import { Canvas, useThree } from '@react-three/fiber'
import { Html, Line, OrbitControls } from '@react-three/drei'
import Icon from './Icon.jsx'
import RubbleScene from './RubbleScene.jsx'
import { InternalTomography3D } from './RubbleScene.jsx'

const rubble = [
  { id: 'B01', position: [1.25, 2.1, 0.52], size: [2.3, 1.65, 1.04], rotation: 0.04 },
  { id: 'B02', position: [4.15, 1.1, 0.48], size: [2.1, 1.55, 0.96], rotation: -0.06 },
  { id: 'B03', position: [4.2, 2.95, 2], size: [2.2, 1.18, 0.56], rotation: -0.05, unstable: true },
  { id: 'B04', position: [6.65, 2.05, 0.5], size: [1.75, 1.8, 1], rotation: 0.08 },
  { id: 'B05', position: [1.6, 4.25, 1.48], size: [2.15, 1.25, 1.12], rotation: -0.12 },
  { id: 'B06', position: [3.3, 4.55, 0.45], size: [1.45, 1.35, 0.9], rotation: 0.05 },
  { id: 'B07', position: [5.3, 4.3, 1.25], size: [1.9, 1.45, 1], rotation: 0.1 },
  { id: 'B08', position: [2.5, 6.15, 0.38], size: [1.8, 1.15, 0.76], rotation: -0.04 },
  { id: 'B09', position: [5.2, 6.25, 0.4], size: [1.75, 1.2, 0.8], rotation: 0.08 },
  { id: 'B10', position: [7.25, 5.2, 0.38], size: [1.25, 1.4, 0.76], rotation: -0.08 },
]

const cameraViews = {
  ISO: { position: [11, -12, 10], up: [0, 0, 1] },
  TOP: { position: [4, 4, 15], up: [0, 1, 0] },
  SIDE: { position: [14, 4, 5], up: [0, 0, 1] },
}

function CameraPreset({ mode, resetKey }) {
  const { camera } = useThree()

  useEffect(() => {
    const view = cameraViews[mode] ?? cameraViews.ISO
    camera.up.set(...view.up)
    camera.position.set(...view.position)
    camera.lookAt(4, 4, 1)
    camera.updateProjectionMatrix()
  }, [camera, mode, resetKey])

  return null
}

function FloorGrid() {
  const gridLines = []
  for (let meter = 0; meter <= 8; meter += 1) {
    gridLines.push(
      <Line
        key={`x-${meter}`}
        points={[[meter, 0, 0.012], [meter, 8, 0.012]]}
        color="#243242"
        lineWidth={0.8}
      />,
      <Line
        key={`y-${meter}`}
        points={[[0, meter, 0.012], [8, meter, 0.012]]}
        color="#243242"
        lineWidth={0.8}
      />,
    )
  }

  return (
    <group>
      <mesh position={[4, 4, -0.07]} receiveShadow>
        <boxGeometry args={[9.8, 9.8, 0.12]} />
        <meshStandardMaterial color="#101923" roughness={1} />
      </mesh>
      {gridLines}
      {Array.from({ length: 9 }, (_, meter) => (
        <group key={`labels-${meter}`}>
          <Html position={[meter, -0.36, 0.025]} center distanceFactor={12} occlude={false}>
            <span className="grid-label">{meter} m</span>
          </Html>
          <Html position={[-0.38, meter, 0.025]} center distanceFactor={12} occlude={false}>
            <span className="grid-label">{meter} m</span>
          </Html>
        </group>
      ))}
    </group>
  )
}

function RubbleBlock({ block, xray, displacement }) {
  const isUnstable = block.unstable === true
  const opacity = isUnstable ? 1 : Math.max(0.28, 1 - (xray / 100) * 0.72)
  const position = [...block.position]
  if (isUnstable) position[2] -= displacement

  return (
    <group position={position} rotation={[0, 0, block.rotation]}>
      <mesh castShadow receiveShadow>
        <boxGeometry args={block.size} />
        <meshStandardMaterial
          color={isUnstable ? '#EF4444' : '#697786'}
          flatShading
          roughness={1}
          transparent={opacity < 1}
          opacity={opacity}
          depthWrite={opacity > 0.8}
        />
      </mesh>
      <mesh>
        <boxGeometry args={[block.size[0] + 0.012, block.size[1] + 0.012, block.size[2] + 0.012]} />
        <meshBasicMaterial
          color={isUnstable ? '#792D33' : '#263442'}
          wireframe
          transparent
          opacity={0.9}
        />
      </mesh>
      <Html
        position={[0, 0, block.size[2] / 2 + 0.03]}
        center
        distanceFactor={12}
        occlude={false}
        zIndexRange={[6, 0]}
      >
        <span className={`block-label${isUnstable ? ' block-label-unstable' : ''}`}>{block.id}</span>
      </Html>
    </group>
  )
}

function ShoringProp() {
  return (
    <group>
      <mesh position={[4.2, 2.95, 0.055]} receiveShadow>
        <boxGeometry args={[0.78, 0.72, 0.1]} />
        <meshStandardMaterial color="#385C4A" roughness={1} />
      </mesh>
      <mesh position={[4.2, 2.95, 0.88]} rotation={[Math.PI / 2, 0, 0]} castShadow>
        <cylinderGeometry args={[0.095, 0.12, 1.55, 12]} />
        <meshStandardMaterial color="#22C55E" roughness={0.85} />
      </mesh>
      <mesh position={[4.2, 2.95, 1.68]}>
        <boxGeometry args={[0.56, 0.5, 0.08]} />
        <meshStandardMaterial color="#22C55E" roughness={0.9} />
      </mesh>
    </group>
  )
}

function SurvivorMarker({ position }) {
  return (
    <Html position={[position.x, position.y, position.z]} center occlude={false} zIndexRange={[10, 0]}>
      <div className="survivor-marker" aria-label="Survivor signal location">
        <span className="survivor-ring survivor-ring-outer" />
        <span className="survivor-ring survivor-ring-inner" />
        <svg viewBox="0 0 24 24" aria-hidden="true">
          <path d="M12 2.8a7.1 7.1 0 0 0-7.1 7.1c0 5 7.1 11.3 7.1 11.3s7.1-6.3 7.1-11.3A7.1 7.1 0 0 0 12 2.8Z" />
          <circle cx="12" cy="10" r="2.4" />
        </svg>
      </div>
    </Html>
  )
}

function EntryMarker() {
  return (
    <group position={[0, 0, 0.1]}>
      <mesh>
        <sphereGeometry args={[0.12, 16, 16]} />
        <meshBasicMaterial color="#22D3EE" />
      </mesh>
      <Html position={[0.48, -0.14, 0.15]} center distanceFactor={13} occlude={false}>
        <span className="entry-label">ENTRY</span>
      </Html>
    </group>
  )
}

function ShiftIndicator({ displacement }) {
  return (
    <group>
      <Line
        points={[[5.35, 2.95, 2.78], [5.35, 2.95, 2.08]]}
        color="#EF4444"
        lineWidth={1.6}
        dashed
        dashSize={0.1}
        gapSize={0.07}
      />
      <Line
        points={[[5.23, 2.95, 2.22], [5.35, 2.95, 2.08], [5.47, 2.95, 2.22]]}
        color="#EF4444"
        lineWidth={1.6}
      />
      <Html position={[5.72, 2.95, 2.36]} center distanceFactor={13} occlude={false}>
        <span className="shift-label">Δ {displacement.toFixed(3)} m</span>
      </Html>
    </group>
  )
}

function Scene({
  xray,
  displacement,
  survivor,
  route,
  mode,
  resetKey,
  outerScan,
  internalScan,
  showInternal3d,
}) {
  const routePoints = route.map((point) => [point.x, point.y, 0.09])

  return (
    <>
      <CameraPreset mode={mode} resetKey={resetKey} />
      <color attach="background" args={['#0B1118']} />
      <ambientLight intensity={1.35} />
      <directionalLight position={[7, -4, 12]} intensity={1.7} />
      <directionalLight position={[-6, 8, 7]} intensity={0.45} />
      <FloorGrid />
      <Line points={routePoints} color="#F59E0B" lineWidth={2} />
      {route.map((point, index) => (
        <mesh key={`route-${index}`} position={[point.x, point.y, 0.105]}>
          <sphereGeometry args={[index === 0 ? 0.07 : 0.055, 12, 12]} />
          <meshBasicMaterial color={index === 0 ? '#22D3EE' : '#F59E0B'} />
        </mesh>
      ))}
      <EntryMarker />
      {outerScan ? (
        <RubbleScene
          xray={xray}
          fallback={(
            <group>
              {rubble.map((block) => (
                <RubbleBlock
                  key={block.id}
                  block={block}
                  xray={xray}
                  displacement={displacement}
                />
              ))}
            </group>
          )}
        />
      ) : (
        rubble.map((block) => (
          <RubbleBlock
            key={block.id}
            block={block}
            xray={xray}
            displacement={displacement}
          />
        ))
      )}
      {internalScan ? (
        <InternalTomography3D
          scan={internalScan}
          visible={showInternal3d}
        />
      ) : null}
      <ShoringProp />
      <SurvivorMarker position={survivor} />
      <ShiftIndicator displacement={displacement} />
      <OrbitControls
        makeDefault
        target={[4, 4, 1]}
        minDistance={7}
        maxDistance={22}
        minPolarAngle={0.12}
        maxPolarAngle={Math.PI / 2.08}
        enableDamping
        dampingFactor={0.08}
      />
    </>
  )
}

function AxisTriad() {
  return (
    <svg className="axis-triad" viewBox="0 0 76 76" role="img" aria-label="Coordinate axes: Z up">
      <path d="M20 55 54 55" stroke="#22D3EE" strokeWidth="2" />
      <path d="m54 55-6-4m6 4-6 4" stroke="#22D3EE" strokeWidth="2" />
      <path d="M20 55 8 43" stroke="#F59E0B" strokeWidth="2" />
      <path d="m8 43 7 1m-7-1 1 7" stroke="#F59E0B" strokeWidth="2" />
      <path d="M20 55 20 12" stroke="#22C55E" strokeWidth="2" />
      <path d="m20 12-4 7m4-7 4 7" stroke="#22C55E" strokeWidth="2" />
      <text x="58" y="60">X</text>
      <text x="2" y="39">Y</text>
      <text x="15" y="10">Z</text>
    </svg>
  )
}

function Legend() {
  return (
    <div className="viewport-legend" aria-label="Scene legend">
      <span className="legend-item"><i className="legend-swatch block-swatch" />Block</span>
      <span className="legend-item"><i className="legend-swatch unstable-swatch" />Unstable</span>
      <span className="legend-item"><i className="legend-bar shoring-swatch" />Shoring</span>
      <span className="legend-item"><i className="legend-dot entry-swatch" />Entry</span>
      <span className="legend-item"><i className="legend-pin survivor-swatch" />Survivor</span>
      <span className="legend-item"><i className="legend-route" />Route</span>
    </div>
  )
}

export default function RubbleViewport({
  survivor,
  route,
  displacement,
  internalScan,
}) {
  const [mode, setMode] = useState('ISO')
  const [resetKey, setResetKey] = useState(0)
  const [xray, setXray] = useState(46)
  const [outerScan, setOuterScan] = useState(false)
  const [showInternal3d, setShowInternal3d] = useState(false)
  const hasInternalScan = Array.isArray(internalScan?.estimated_velocity_mps)
    && internalScan.estimated_velocity_mps.length === 8

  useEffect(() => {
    setShowInternal3d(Boolean(hasInternalScan))
  }, [hasInternalScan, internalScan])

  function resetView() {
    setMode('ISO')
    setXray(46)
    setResetKey((current) => current + 1)
  }

  return (
    <section className="viewport-panel" aria-label="Interactive rubble field">
      <Canvas
        className="rubble-canvas"
        camera={{
          position: cameraViews.ISO.position,
          up: cameraViews.ISO.up,
          fov: 42,
          near: 0.1,
          far: 100,
        }}
        dpr={[1, 1.5]}
        onCreated={({ camera }) => {
          camera.up.set(0, 0, 1)
          camera.lookAt(4, 4, 1)
        }}
      >
        <Scene
          xray={xray}
          displacement={displacement}
          survivor={survivor}
          route={route}
          mode={mode}
          resetKey={resetKey}
          outerScan={outerScan}
          internalScan={hasInternalScan ? internalScan : null}
          showInternal3d={showInternal3d}
        />
      </Canvas>

      <div className="viewport-heading">
        <span className="viewport-kicker">RUBBLE FIELD</span>
        <span className="viewport-dimensions">1 m GRID · 0–8 m</span>
      </div>

      <div className="viewport-toolbar" aria-label="Viewport controls">
        <div className="view-buttons" role="group" aria-label="Camera view">
          {['ISO', 'TOP', 'SIDE'].map((view) => (
            <button
              className={`view-button${mode === view ? ' is-selected' : ''}`}
              type="button"
              key={view}
              aria-pressed={mode === view}
              onClick={() => setMode(view)}
            >
              {view}
            </button>
          ))}
        </div>
        <label className="xray-control" htmlFor="xray-slider">
          <span>X-RAY</span>
          <input
            id="xray-slider"
            type="range"
            min="0"
            max="100"
            value={xray}
            onChange={(event) => setXray(Number(event.target.value))}
            aria-label="X-ray opacity"
          />
        </label>
        <button
          className={`outer-scan-chip${outerScan ? ' is-active' : ''}`}
          type="button"
          aria-pressed={outerScan}
          onClick={() => setOuterScan((enabled) => !enabled)}
        >
          OUTER SCAN
        </button>
        <button className="reset-button" type="button" onClick={resetView}>
          <Icon name="reset" size={16} />
          <span>Reset</span>
        </button>
      </div>

      {hasInternalScan ? (
        <button
          className={`internal-tomography-chip${showInternal3d ? ' is-active' : ''}`}
          type="button"
          aria-pressed={showInternal3d}
          onClick={() => setShowInternal3d((visible) => !visible)}
        >
          SYNTHETIC TOMOGRAPHY (3D)
        </button>
      ) : null}

      <Legend />
      <AxisTriad />
    </section>
  )
}
