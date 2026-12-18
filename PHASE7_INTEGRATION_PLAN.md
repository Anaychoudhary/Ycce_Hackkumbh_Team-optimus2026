# SUB-SURFACE — Phase 7 Frontend–Backend Integration Plan

> **Audit Scope & Status:** This document is a pre-implementation audit and integration blueprint based on direct inspection of `frontend/` and `backend/` on branch `main` (`a5c90c3`). No source code has been modified yet.

---

## 1. Executive Summary

- **Frontend (`frontend/`):** React `18.3.1` + Vite `5.4.21` + Three.js (`^0.172.0`) + `@react-three/fiber` (`^8.18.0`) + `@react-three/drei` (`^9.122.0`). All UI styling and SVG icons are bundled locally (`system-ui` fonts, inline SVGs)—no external network or cloud API calls exist.
- **Backend (`backend/`):** FastAPI (`main.py`, `routes.py`, `models.py`) exposing **12 endpoints** across Phases 1–6, with **43 passing pytest tests**.
- **Current Integration Gap:** `frontend/src/services/api.js` currently wires only **6 endpoints** (`health`, `analyze`, `simulateRemoval`, `shoring`, `route`, `localize`), of which `App.jsx` actively calls only **5** (the Phase 1 health + mock endpoints). `api.localize` is defined in `api.js` but never called by the UI, and **6 Phase 4–6 endpoints** (`/api/decoy-test`, `/api/structure/generate`, `/api/structure/{scene_id}`, `/api/structure/{scene_id}/voids`, `/api/structure/{scene_id}/defects`, `/api/structure/{scene_id}/stability`) are not yet integrated.
- **3D Viewport Gap:** `frontend/src/components/RubbleViewport.jsx` renders a hardcoded 10-block `rubble` array, hardcoded `ShoringProp` and `ShiftIndicator` positions, and an `8m × 8m` grid rather than backend `BuildingScene` blocks, voids, entry holes, and stability relationships.

---

## 2. Complete Backend API Audit vs. `frontend/src/services/api.js`

| # | Method & Path | Phase | Status | Request Schema (`backend/models.py`) | Response Schema (`backend/models.py`) | Current `frontend/src/services/api.js` Status |
|---|---|---|---|---|---|---|
| 1 | `GET /api/health` | 1 | Real | None | `HealthResponse`: `{ status, project, version }` | **Wired & Used** (`api.health`) |
| 2 | `POST /api/analyze` | 1 | **Mock** | `AnalyzeRequest \| None`: `{ sensor_id, signal_strength, notes }` | `AnalyzeResponse`: `{ detected, position_m, confidence, status }` | **Wired & Used** (`api.analyze`) |
| 3 | `POST /api/simulate-removal` | 1 | **Mock** | `SimulateRemovalRequest \| None`: `{ block_id }` | `SimulateRemovalResponse`: `{ block_id, max_displacement_m, threshold_m, unstable }` | **Wired & Used** (`api.simulateRemoval`) |
| 4 | `POST /api/shoring` | 1 | **Mock** | `ShoringRequest \| None`: `{ block_id, prop_capacity_kn, prop_count }` | `ShoringResponse`: `{ factor_of_safety, target_factor_of_safety, passes }` | **Wired & Used** (`api.shoring`) |
| 5 | `POST /api/route` | 1 | **Mock** | `RouteRequest \| None`: `{ start: Point3D, goal: Point3D }` | `RouteResponse`: `{ found, distance_m, risk, path: Point3D[] }` | **Wired & Used** (`api.route`) |
| 6 | `POST /api/localize` | 3 | Real | `LocalizeRequest \| None`: `{ scenario_id, scenario_dir, apply_bandpass, bandpass_low_hz, bandpass_high_hz }` | `LocalizeResponse`: `{ scenario_name, success, estimated_position_m, confidence, valid_tdoa_pairs, total_tdoa_pairs, rms_residual_s, diagnostics, tdoa_estimates }` | **Wired in `api.js`, UNUSED in `App.jsx`** (missing JSDoc return typedef) |
| 7 | `POST /api/decoy-test` | 4 | Real | `DecoyTestRequest \| None` (inherits `LocalizeRequest`) | `DecoyTestResponse`: `{ scenario_name, classification, confidence, evidence_score, estimated_position_m, features, sensor_features, tdoa_estimates, reasons, warnings }` | **Missing** |
| 8 | `POST /api/structure/generate` | 5 | Real | `StructureGenerateRequest \| None`: `{ preset, seed, scene_id, scene_name, voxel_size_m }` | `BuildingScene`: `{ scene_id, scene_name, dimensions_m, blocks, voids, entry_holes, metadata }` | **Missing** |
| 9 | `GET /api/structure/{scene_id}` | 5 | Real | Path param `scene_id` | `BuildingScene` | **Missing** |
| 10 | `GET /api/structure/{scene_id}/voids` | 5 | Real | Path param `scene_id` | `StructureVoidsResponse`: `{ scene_id, scene_name, void_count, entry_hole_count, total_void_volume_m3, voids, entry_holes, disclaimer }` | **Missing** |
| 11 | `POST /api/structure/{scene_id}/defects` | 5 | Real | `ApplyDefectsRequest`: `{ observations: DefectObservation[] }` | `ApplyDefectsResponse`: `{ scene_id, applied_defects, updated_blocks, disclaimer }` | **Missing** |
| 12 | `POST /api/structure/{scene_id}/stability` | 6 | Real | `StabilityAnalysisRequest \| None` (`StabilityConfig` fields) | `StabilityAnalysisResponse`: `{ scene_id, overall_risk, risk_explanation, total_blocks, supported_blocks, unsupported_blocks, estimated_total_mass_kg, estimated_total_load_n, block_results, support_relationships, instability_indicators, warnings, assumptions, disclaimer }` | **Missing** |

---

## 3. Identified Issues, Mismatches, and Risks

### 3.1 CORS Origin Mismatch (`backend/main.py` vs. `frontend/vite.config.js`)
- `backend/main.py` (line 27) configures `ALLOWED_ORIGINS = ["http://localhost:5173"]`.
- `frontend/vite.config.js` configures `server: { host: '0.0.0.0', port: 5173, strictPort: true }`.
- **Issue:** If the user opens the Vite URL at `http://127.0.0.1:5173`, browser preflight/CORS requests to `http://127.0.0.1:8000` will be blocked by the backend unless `"http://127.0.0.1:5173"` is also added to `ALLOWED_ORIGINS` (or a Vite dev proxy is configured).

### 3.2 Error-Handling Gaps in `frontend/src/services/api.js`
- **Pydantic `422` validation arrays discarded:** On `422` errors, `backend/main.py` returns `{"error": "Invalid request payload", "detail": [...]}` where `detail` is a list of `{loc, msg, type}`. In `api.js` (lines 94–100), `typeof data?.detail === 'string'` evaluates to `false`, falling back to `"Invalid request payload"` and hiding which field failed.
- **Timeout/offline error clarity:** `AbortSignal.timeout(8000)` throws a `DOMException` (`TimeoutError`) or `TypeError: Failed to fetch` when FastAPI is stopped. Surfacing explicit offline/timeout guidance in `api.js` will improve operator diagnostics.

### 3.3 Null-Safety Risk on Real Localization & Detection Responses
- `POST /api/analyze` (Phase 1 mock) always returns `position_m: {x, y, z}`.
- In contrast, `POST /api/localize` and `POST /api/decoy-test` return `estimated_position_m: null` whenever localization fails (`success: false`) or when `classification` is `GENERATOR_NOISE`, `AMBIGUOUS_SIGNAL`, or `NO_DETECTION` (e.g., `scenario_b`).
- `SurvivorPanel` (`ActionPanels.jsx` lines 54–80) and `SurvivorMarker` (`RubbleViewport.jsx` line 141) read `.x`, `.y`, `.z` unconditionally and would crash React with a `TypeError` if passed `null`.

### 3.4 3D Coordinate & Geometry Convention Mismatches
1. **Box Anchor Convention (Minimum Corner vs. Three.js Centre):**
   - Backend `RubbleBlock.position_m`, `Void.position_m`, and `EntryHole.position_m` represent the **minimum corner** `(x_min, y_min, z_min)` with extents `dimensions_m = (length, width, height)`.
   - Three.js `<boxGeometry args={[L, W, H]} />` centers geometry at the group `position`. Rendering raw `position_m` without adding `0.5 * dimensions_m` will shift every block and sink ground-level blocks below `z = 0`.
2. **Subsurface Negative-Z Survivor Coordinates:**
   - Phase 1 mock uses `z = +2.0 m`, whereas Phase 2/3 real scenarios place surface sensors near `z ≈ 0` (`-0.1 .. +0.5 m`) and buried sources at **negative `z`** (e.g., `scenario_a`: `{x: 2.61, y: 5.10, z: -2.42}`).
   - `RubbleViewport.jsx` currently draws an opaque floor slab at `z = -0.07` and restricts `OrbitControls` `maxPolarAngle={Math.PI / 2.08}` (cannot look beneath `z = 0`). Negative-Z markers need a surface projection / vertical depth-drop line and translucent ground plane so subsurface detections remain clearly visible.
3. **Hardcoded Viewport Dimensions & Block List:**
   - `RubbleViewport.jsx` hardcodes `rubble` (`B01..B10`), an `8m × 8m` `FloorGrid`, `CameraPreset` `lookAt(4, 4, 1)`, `ShoringProp` at `[4.2, 2.95, ...]`, and `ShiftIndicator` at `[5.35, 2.95, ...]`.
   - `ActionPanels.jsx` (`StructuralPanel`, line 120) hardcodes `B01..B10`, whereas generated scenes have `13` (`small_room`), `25` (`medium_building`), or `47` (`complex_multi_slab`) blocks.

### 3.5 Signal Scenario Availability Gap
- `POST /api/localize` and `POST /api/decoy-test` read saved CSV scenarios (`scenario_a`, `scenario_b`) from `backend/generated_signals/`.
- Currently, `backend/generate_scenarios.py` runs via CLI; there is no HTTP endpoint to list available signal scenarios or generate custom signal scenarios from the browser. During Phase 7, the frontend should provide a scenario selector (`scenario_a`, `scenario_b`) and document whether a lightweight `GET /api/signals/scenarios` listing endpoint is desirable (optional, strictly read-only on `metadata.json`—never `ground_truth.json`).

### 3.6 Phase 1 Mock Endpoints Still Remain Mocked
- `POST /api/simulate-removal`, `POST /api/shoring`, and `POST /api/route` still return static mock data on the backend. Phase 7 must preserve them without breaking existing UI controls, while clearly labeling mock vs. real Phase 3–6 results so users are never misled.

---

## 4. Detailed Feature-by-Feature Integration Mapping

| # | Capability | Backend Endpoint(s) | Frontend Target(s) | Data Mapping & UI Behavior |
|---|---|---|---|---|
| 1 | **Backend Health & Connectivity** | `GET /api/health` | `Header` in `App.jsx`, `api.js` | Keep existing `checkHealth()` polling on mount + `Retry` button + `Diagnostics` popover. Expand `ALLOWED_ORIGINS` in `backend/main.py` to include `http://127.0.0.1:5173`. Show clear offline banner/status when unreachable; keep `Preview Mock` switch working offline. |
| 2 | **Signal Analysis & Generation** | `POST /api/analyze` (legacy mock) + `POST /api/localize` / `POST /api/decoy-test` (real) | `SurvivorPanel` (`ActionPanels.jsx`), `api.js` | Provide a scenario selector (`scenario_a`, `scenario_b`) and bandpass toggle in `SurvivorPanel`. Keep `Preview Mock` mode using mock responses when offline; in live mode, run Phase 3/4 real signal endpoints (or allow comparing with mock `/api/analyze` if desired). Note: Phase 2 CSV generation stays local/offline via `generate_scenarios.py`. |
| 3 | **3D Survivor Localization** | `POST /api/localize` | `SurvivorPanel`, `RubbleViewport` (`SurvivorMarker`) | Map `estimated_position_m` (null-safe!), `confidence`, `success`, `valid_tdoa_pairs / total_tdoa_pairs`, `rms_residual_s`, and `diagnostics`. Render `SurvivorMarker` only when `estimated_position_m !== null`; when `z < 0`, draw a dashed vertical depth line from `(x, y, 0)` to `(x, y, z)` and translucent floor grid. |
| 4 | **Multi-Sensor Detection & Decoy Rejection** | `POST /api/decoy-test` | `SurvivorPanel` / Detection diagnostics badge & breakdown | Call `POST /api/decoy-test` with selected `scenario_id`. Display exact `classification` badge (`POSSIBLE_BURIED_SOURCE` → amber/green, `GENERATOR_NOISE` → cyan/slate decoy badge, `AMBIGUOUS_SIGNAL` → amber, `NO_DETECTION` → neutral), `evidence_score`, `confidence`, `features` summary (`mean_snr_db`, `sensors_with_generator_harmonics`, `valid_tdoa_pairs`, `tdoa_consistent`), and `reasons`. |
| 5 | **Synthetic Rubble Scene Generation** | `POST /api/structure/generate`, `GET /api/structure/{scene_id}` | New scene controls in `ActionPanels.jsx` (or top structural bar) + `RubbleViewport.jsx` | Allow selecting `preset` (`small_room`, `medium_building`, `complex_multi_slab`), `seed`, and loading by `scene_id`. Store active `BuildingScene` in `App.jsx` state. Replace hardcoded `rubble` with `scene.blocks`, dynamically resize `FloorGrid` and `CameraPreset` target/distance to `scene.dimensions_m`, and dynamically populate the block `<select>` dropdown (`B01..Bnn`). |
| 6 | **Internal Void & Entry-Hole Visualization** | `GET /api/structure/{scene_id}/voids` | `RubbleViewport.jsx` + Void/Entry summary in `ActionPanels.jsx` | Render `voids` as translucent wireframe/shaded volumes (`position_m + 0.5 * dimensions_m`) colored by `accessibility_status` (`CANDIDATE_OPENING` vs. `INTERNAL_CAVITY`) and `entry_holes` as cyan perimeter portal boxes/frames with `clearance_m` labels. Always display the backend `disclaimer` (never certify safe human entry). |
| 7 | **Structural Stability & Load Analysis** | `POST /api/structure/{scene_id}/stability`, `POST /api/structure/{scene_id}/defects` | `StructuralPanel` (`ActionPanels.jsx`) + `RubbleViewport.jsx` | Trigger stability analysis after scene generation or on button click. Display `overall_risk` (`GREEN`, `YELLOW`, `RED`), `supported_blocks` / `unsupported_blocks`, `estimated_total_mass_kg`, `estimated_total_load_n`, `instability_indicators`, `warnings`, `assumptions`, and `disclaimer`. Allow selecting any block to inspect its `BlockStabilityResult` (`estimated_self_weight_n`, `estimated_transferred_load_n`, `estimated_total_load_n`, `supporting_block_ids`, `stability_indicators`) and optionally apply a defect via `/defects` then re-run stability. |

---

## 5. Three.js Visualization Plan (`frontend/src/components/RubbleViewport.jsx`)

To preserve the existing dark command-center aesthetic while replacing hardcoded demo geometry with real backend Phase 5–6 data:

1. **Dynamic Coordinate Transform Helper:**
   ```js
   // Backend stores min-corner (x, y, z) + (length, width, height);
   // Three.js boxGeometry centers at group position.
   const center = [
     block.position_m.x + block.dimensions_m.length / 2,
     block.position_m.y + block.dimensions_m.width / 2,
     block.position_m.z + block.dimensions_m.height / 2,
   ]
   ```
   - Fallback: if no `BuildingScene` has been generated yet (initial mount or `Preview Mock` mode), keep the existing 10-block demo scene so the viewport is immediately functional offline without regressing Phase 1 preview.
2. **Actual Block Dimensions, Positions & Stability Coloring:**
   - Render `<boxGeometry args={[dimensions_m.length, dimensions_m.width, dimensions_m.height]} />` at `center` (rotation `0` since backend Phase 5/6 uses AABBs).
   - Color blocks using Phase 6 `BlockStabilityResult`:
     - Selected block highlight outline (`#22D3EE` cyan wireframe).
     - `UNSUPPORTED_BLOCK` / `EXCESSIVE_OVERHANG` / `SEVERE_CONCRETE_DEFECT` → red (`#EF4444`).
     - Moderate indicators (`POOR_SUPPORT_DISTRIBUTION`, `UNSTABLE_CONTACT_ARRANGEMENT`, `EXISTING_DEFECT_CONCERN`, `AMBIGUOUS_OVERLAPPING_GEOMETRY`) → amber (`#F59E0B`).
     - Supported blocks with no indicators → slate (`#697786`) modulated by the existing `X-RAY` opacity slider.
3. **Internal Voids & Entry Holes:**
   - Toggleable overlay layers (Voids / Entry Holes / Load Paths):
   - **Voids:** translucent tinted wireframe/volume boxes (`#38BDF8` sky-blue for `CANDIDATE_OPENING`, `#A855F7` muted violet for `INTERNAL_CAVITY`) with `V01 (43.1 m³)` label.
   - **Entry Holes:** bright cyan perimeter frame/wireframe (`#22D3EE`) with `H01 · 1.75 m` clearance badge (`CANDIDATE_OPENING` vs. `RESTRICTED_SPACE`).
4. **Support & Load Relationships:**
   - Draw directional vertical/angled `<Line>` segments between each `support_relationships` pair (`supporting_block_id` centre → `supported_block_id` centre), colored by `contact_type` (`FACE_CONTACT` green/cyan vs. `INTERSECTING_JOINT` amber dashed) with thickness/opacity scaled by `load_share_fraction` (or filtered to the `selectedBlock` to avoid visual clutter on 47-block `complex_multi_slab` scenes!).
5. **Survivor Localization & Detection State:**
   - Render `<SurvivorMarker />` only when `estimated_position_m` is non-null.
   - Make `FloorGrid` semi-transparent (`opacity: 0.72`, sized dynamically to `Math.ceil(Math.max(dims.length, dims.width))`) and draw a vertical dashed drop-line from `(x, y, 0)` to `(x, y, z)` whenever `z < 0` so buried coordinates (`z = -2.4 m`) are unmistakable.
   - Show a compact detection status pill in the viewport HUD (`POSSIBLE_BURIED_SOURCE`, `GENERATOR_NOISE`, `AMBIGUOUS_SIGNAL`, `NO_DETECTION`).
6. **Dynamic Camera Framing:**
   - Compute scene centre `[L/2, W/2, H/2]` and radius `R = max(L, W, H)` so `ISO`, `TOP`, `SIDE`, and `OrbitControls.target` automatically frame `small_room` (`6×5×3.5`), `medium_building` (`10×8×5.5`), and `complex_multi_slab` (`14×12×7.5`).

---

## 6. Offline Compatibility Verification

- **Zero Cloud/External AI Dependencies:** Confirmed via search across `frontend/` (`index.html`, `styles.css`, `src/`): no CDN fonts, no external scripts, no cloud APIs, and `backend/` runs 100% locally using NumPy, SciPy, and local JSON/CSV storage.
- **Local FastAPI Communication:** Configured via `VITE_API_BASE_URL` (default `http://127.0.0.1:8000`).
- **Graceful Degradation When Backend Is Offline:**
  - Startup `GET /api/health` catches network errors, updates header pill to `OFFLINE • API`, stores diagnostics in `apiError`, and allows `Retry`.
  - `Preview Mock` mode continues to work completely offline without throwing errors.
  - Live actions against Phase 3–6 endpoints catch connection errors cleanly and show non-crashing error notices without corrupting existing state.

---

## 7. Recommended Implementation Order

1. **Step 1 — Backend CORS & Frontend API Client (`backend/main.py`, `frontend/src/services/api.js`):**
   - Add `"http://127.0.0.1:5173"` to `ALLOWED_ORIGINS` in `backend/main.py` (keep all backend algorithms & schemas unchanged).
   - Update `api.js`: fix `422` validation error formatting for array `detail`, improve offline/timeout error messages, add JSDoc types and adapters for `decoyTest`, `generateStructure`, `getStructure`, `getStructureVoids`, `applyDefects`, and `analyzeStability`.
2. **Step 2 — App State & Signal/Detection Integration (`frontend/src/App.jsx`, `frontend/src/components/ActionPanels.jsx`):**
   - Wire `POST /api/localize` and `POST /api/decoy-test` with a scenario selector (`scenario_a`, `scenario_b`), null-safe coordinate rendering, classification badge, and detection feature readout while keeping `Preview Mock` and Phase 1 mock buttons intact.
3. **Step 3 — Structure Generation, Voids, Defects & Stability State (`App.jsx`, `ActionPanels.jsx`):**
   - Add scene preset (`small_room`, `medium_building`, `complex_multi_slab`) + seed controls, dynamic block selector (`scene.blocks`), stability risk banner (`GREEN`/`YELLOW`/`RED`), per-block load/indicator inspection, and optional defect application.
4. **Step 4 — Three.js Rubble, Void, Load & Subsurface Rendering (`frontend/src/components/RubbleViewport.jsx`, `frontend/src/styles.css`):**
   - Implement min-corner-to-center transform, risk-colored blocks, translucent voids/entry-hole overlays, selected-block support load lines, dynamic grid/camera sizing, and subsurface negative-Z drop-line marker.
5. **Step 5 — End-to-End & Regression Testing:**
   - Run full backend `pytest` suite (`43` tests) + `npm run build` (`vite build`) + live browser/API verification across `GET /api/health`, `POST /api/localize`, `POST /api/decoy-test`, `POST /api/structure/generate`, `GET /api/structure/{scene_id}/voids`, `POST /api/structure/{scene_id}/defects`, and `POST /api/structure/{scene_id}/stability`.

---

## 8. Testing Strategy

1. **Backend Regression Tests (`backend/`):**
   - Run `.\.venv\Scripts\python.exe -m pytest backend -v` after adding `"http://127.0.0.1:5173"` to CORS and add a CORS test case in `backend/test_main.py` verifying `http://127.0.0.1:5173`.
2. **Frontend Build & Static Verification (`frontend/`):**
   - Run `npm install` and `npm run build` in `frontend/` to verify zero Vite/Rollup syntax or import errors.
   - Optionally add lightweight Vitest/Node unit tests for pure coordinate-conversion helpers (`minCornerToCenter`, `422` error formatter) without altering UI layout.
3. **Live Integration Verification (Both Servers Running):**
   - Start FastAPI (`uvicorn main:app --reload --port 8000`) and Vite (`npm run dev`).
   - Verify with live browser / headless check or API checks:
     - `scenario_a` → `POSSIBLE_BURIED_SOURCE`, localized marker near `(2.61, 5.10, -2.42)` rendered safely with subsurface depth indicator.
     - `scenario_b` → `GENERATOR_NOISE`, `estimated_position_m: null` handled cleanly without UI crash.
     - Generate `small_room`, `medium_building`, and `complex_multi_slab` → real blocks, voids, entry holes, and `RED`/`YELLOW`/`GREEN` stability results render at exact positions and sizes.
     - Apply a `CRACK` or `EXPOSED_REBAR` defect and re-run stability → block strength and stability indicators update visibly.
     - Stop FastAPI → UI transitions cleanly to `OFFLINE • API` and `Preview Mock` still operates offline.

---

## 9. Known Limitations & Honest Constraints

- **Phase 1 Mock Routes Unchanged:** `/api/simulate-removal`, `/api/shoring`, and `/api/route` still return static placeholder values unless explicitly upgraded in a future phase; the UI must clearly label them as simulation placeholders alongside real Phase 3–6 results.
- **No HTTP Signal Generator Endpoint:** Signal datasets (`scenario_a`, `scenario_b`) are pre-generated locally by `backend/generate_scenarios.py`; browser users can switch between available saved scenarios unless a signal-generation endpoint is later requested.
- **Frontend Packages Not Installed Yet:** `frontend/node_modules/` does not currently exist on disk (`npm install` will be needed before running `npm run dev` or `npm run build`).
- **Safety & Engineering Disclaimers:** All localization, decoy classification, void volume, entry-hole clearance, and structural stability outputs are synthetic prototype calculations and must continue displaying backend disclaimers (never certifying safe human entry or structural safety).
