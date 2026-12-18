# SUB-SURFACE Backend

Beginner-friendly FastAPI foundation (Phase 1), synthetic multi-channel geophone signal generator (Phase 2), and signal processing + 3D TDOA source localization (Phase 3) for the **SUB-SURFACE** hackathon project.

> **Notes & Limitations:**
> - Phase 1 endpoints (`/api/analyze`, `/api/simulate-removal`, `/api/shoring`, `/api/route`) still return temporary mock data for frontend integration and do **not** represent real sensor detection or structural safety calculations.
> - Phase 2 & Phase 3 use a **simplified homogeneous-medium model** (constant scalar wave velocity, straight-line Euclidean distance). Synthetic localization accuracy on generated signals does **not** prove real-world rescue localization accuracy in wet reinforced concrete or heterogeneous rubble.

## Project Structure

- `main.py` — FastAPI app setup, CORS configuration (`http://localhost:5173`), and JSON error handlers
- `models.py` — Pydantic request and response models for all endpoints (including `POST /api/localize`)
- `routes.py` — API endpoint definitions under `/api/*`
- `sensor_config.py` — Five virtual geophone sensors (3D coordinates in metres) and Scenario A / B presets
- `signal_models.py` — Pydantic models for signal simulation, waveforms, metadata, and separate ground truth
- `signal_generator.py` — Synthetic seismic/acoustic signal propagation, noise synthesis, and CSV/JSON export
- `generate_scenarios.py` — CLI script to generate Scenario A and Scenario B datasets into `generated_signals/`
- `signal_processing.py` — CSV loader, demeaning, and optional SciPy zero-phase Butterworth band-pass filtering
- `tdoa.py` — Normalized Cross-Correlation (NCC) pairwise TDOA estimation with physical lag bounds and safeguards
- `localization.py` — Nonlinear least-squares 3D TDOA trilateration solver (never reads `ground_truth.json`)
- `localization_evaluation.py` — Post-localization evaluation against `ground_truth.json`
- `test_main.py`, `test_signal_generator.py`, `test_localization.py` — Automated test suites
- `requirements.txt` — Python dependencies (`fastapi`, `uvicorn`, `pydantic`, `numpy`, `scipy`, `httpx`, `pytest`)

## 1. Install Dependencies

From the project root (`SUB-SURFACE`), using your virtual environment:

```powershell
.\.venv\Scripts\Activate.ps1
pip install -r backend\requirements.txt
```

*(Note: `scipy` was added in Phase 3 for zero-phase Butterworth band-pass filtering and nonlinear least-squares 3D optimization.)*

## 2. Generate Synthetic Sensor Signals (Phase 2)

```powershell
.\.venv\Scripts\python.exe backend\generate_scenarios.py
```

This creates:
- `backend/generated_signals/scenario_a/` — Buried vibration source + background & water noise
- `backend/generated_signals/scenario_b/` — Empty rubble + generator noise (no buried source)

## 3. Run the Backend Server & `POST /api/localize`

Start the FastAPI development server from inside `backend/`:

```powershell
cd backend
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

Once running:
- Health check: `http://localhost:8000/api/health`
- Interactive Swagger docs: `http://localhost:8000/docs`
- Localize Scenario A via PowerShell:
```powershell
Invoke-RestMethod -Uri "http://localhost:8000/api/localize" -Method Post -ContentType "application/json" -Body '{"scenario_id":"scenario_a"}'
```

## 4. Run Localization + Evaluation on Scenario A from CLI

```powershell
cd backend
..\.venv\Scripts\python.exe -c "from signal_processing import load_scenario_signals, preprocess_waveforms; from tdoa import estimate_all_tdoas; from localization import localize_source_3d; from localization_evaluation import evaluate_localization; loaded = load_scenario_signals('generated_signals/scenario_a'); proc = preprocess_waveforms(loaded.waveforms); tdoas = estimate_all_tdoas(proc, loaded.metadata.wave_velocity_mps); loc = localize_source_3d(loaded.metadata.sensor_locations, tdoas, loaded.metadata.wave_velocity_mps); ev = evaluate_localization(loc, 'generated_signals/scenario_a'); print(ev.model_dump_json(indent=2))"
```

## 5. Run the Complete Automated Test Suite

From the project root:

```powershell
.\.venv\Scripts\python.exe -m pytest backend -v
```
