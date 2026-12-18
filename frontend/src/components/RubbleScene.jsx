import { Component, Suspense, useEffect, useMemo } from 'react'
import { Edges, Html, Line } from '@react-three/drei'
import { useLoader } from '@react-three/fiber'
import { Box3, Group, Vector3 } from 'three'
import { DRACOLoader } from 'three/examples/jsm/loaders/DRACOLoader.js'
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js'

const dracoLoader = new DRACOLoader()
dracoLoader.setDecoderPath('/draco/')
const CELL_SIZE = 1
const GRID_SIZE = 8
const INTERNAL_SLICE_HEIGHT = 1.05
const SOLID_SLAB_HEIGHT = 0.07
const VOID_VOXEL_HEIGHT = 0.82

class SceneErrorBoundary extends Component {
  state = { hasError: false }

  static getDerivedStateFromError() {
    return { hasError: true }
  }

  componentDidCatch(error) {
    console.error('Outer debris model failed to load.', error)
  }

  render() {
    return this.state.hasError ? this.props.fallback : this.props.children
  }
}

function OuterDebrisModel({ xray }) {
  const gltf = useLoader(
    GLTFLoader,
    '/models/outer_debris.glb',
    (loader) => loader.setDRACOLoader(dracoLoader),
  )

  const model = useMemo(() => {
    const root = new Group()
    const scene = gltf.scene.clone(true)
    root.add(scene)
    root.rotation.x = Math.PI / 2

    scene.traverse((object) => {
      if (!object.isMesh) return
      object.material = Array.isArray(object.material)
        ? object.material.map((material) => material.clone())
        : object.material.clone()
    })

    let bounds = new Box3().setFromObject(root)
    const dimensions = bounds.getSize(new Vector3())
    const footprint = Math.max(dimensions.x, dimensions.y)
    const scale = footprint > 0 ? 7.6 / footprint : 1
    root.scale.setScalar(scale)
    bounds = new Box3().setFromObject(root)
    const center = bounds.getCenter(new Vector3())
    root.position.set(4 - center.x, 4 - center.y, 0.02 - bounds.min.z)

    return root
  }, [gltf.scene])

  useEffect(() => {
    const opacity = Math.max(0.28, 1 - (xray / 100) * 0.72)
    model.traverse((object) => {
      if (!object.isMesh) return
      const materials = Array.isArray(object.material) ? object.material : [object.material]
      materials.forEach((material) => {
        material.transparent = opacity < 1
        material.opacity = opacity
        material.depthWrite = opacity > 0.8
        material.needsUpdate = true
      })
    })
  }, [model, xray])

  return <primitive object={model} dispose={null} />
}

export default function RubbleScene({ xray, fallback }) {
  return (
    <SceneErrorBoundary fallback={fallback}>
      <Suspense
        fallback={
          <Html center>
            <span className="scan-load-label">Loading outer debris scan…</span>
          </Html>
        }
      >
        <OuterDebrisModel xray={xray} />
      </Suspense>
    </SceneErrorBoundary>
  )
}

export function InternalTomography3D({ scan, visible }) {
  const grid = scan.estimated_velocity_mps
  const threshold = Number.isFinite(scan.threshold_mps) ? scan.threshold_mps : 1600
  const routeCells = scan.route?.found && Array.isArray(scan.route.path)
    ? scan.route.path.filter(
      (cell) => Array.isArray(cell) &&
        cell.length >= 2 &&
        Number.isFinite(cell[0]) &&
        Number.isFinite(cell[1]),
    )
    : []
  const routePoints = routeCells.map(([row, col]) => [
    (col + 0.5) * CELL_SIZE,
    (row + 0.5) * CELL_SIZE,
    INTERNAL_SLICE_HEIGHT + VOID_VOXEL_HEIGHT + 0.08,
  ])
  const validGrid = Array.isArray(grid) &&
    grid.length === GRID_SIZE &&
    grid.every((row) => Array.isArray(row) && row.length === GRID_SIZE)

  if (!validGrid) return null

  return (
    <group name="internal-tomography-3d" visible={visible}>
      {grid.flatMap((row, rowIndex) =>
        row.map((velocity, colIndex) => {
          if (!Number.isFinite(velocity)) return null
          const isVoid = velocity < threshold
          const boxHeight = isVoid ? VOID_VOXEL_HEIGHT : SOLID_SLAB_HEIGHT
          return (
            <mesh
              key={`${rowIndex}-${colIndex}`}
              position={[
                (colIndex + 0.5) * CELL_SIZE,
                (rowIndex + 0.5) * CELL_SIZE,
                INTERNAL_SLICE_HEIGHT + boxHeight / 2,
              ]}
            >
              <boxGeometry args={[CELL_SIZE * 0.9, CELL_SIZE * 0.9, boxHeight]} />
              {isVoid ? (
                <>
                  <meshStandardMaterial
                    color="#D58A2E"
                    emissive="#6B390D"
                    emissiveIntensity={0.65}
                    transparent
                    opacity={0.72}
                    depthWrite={false}
                    roughness={0.45}
                  />
                  <Edges color="#FFD08A" threshold={10} />
                </>
              ) : (
                <meshBasicMaterial
                  color="#7894AE"
                  transparent
                  opacity={0.18}
                  depthWrite={false}
                />
              )}
            </mesh>
          )
        }),
      )}
      {routePoints.length > 1 ? (
        <>
          <Line
            points={routePoints}
            color="#F59E0B"
            lineWidth={8}
            transparent
            opacity={0.28}
          />
          <Line
            points={routePoints}
            color="#FFE2A8"
            lineWidth={2}
          />
        </>
      ) : null}
    </group>
  )
}
