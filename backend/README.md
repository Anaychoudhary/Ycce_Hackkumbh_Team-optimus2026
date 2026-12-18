# SUB-SURFACE Backend

Beginner-friendly FastAPI foundation (Phase 1), synthetic multi-channel geophone signal generator (Phase 2), signal processing + 3D TDOA source localization (Phase 3), and multi-sensor detection & generator decoy rejection (Phase 4) for the **SUB-SURFACE** hackathon project.

> **Notes & Limitations:**
> - Phase 1 endpoints (`/api/analyze`, `/api/simulate-removal`, `/api/shoring`, `/api/route`) still return temporary mock data for frontend integration and do **not** represent real sensor detection or structural safety calculations.
> - Phases 2–4 are validated **only on synthetic signals** generated with a simplified homogeneous-medium propagation model. Measured benchmark scores do **not** prove real-world buried-person detection accuracy in collapsed rubble or wet reinforced concrete.

## Project Structure

- `main.py` — FastAPI app setup, CORS (`http://localhost:5173`), and JSON error handlers
- `models.py` — Pydantic request/response models (including `POST /api/localize` and `POST /api/decoy-test`)
- `routes.py` — API route handlers under `/api/*`
- `sensor_config.py` — Five virtual geophone sensors (`G1`–`G5`, 3D coordinates in metres) and Scenario A / B presets
- `signal_models.py` — Pydantic models for signal simulation, waveforms, metadata, and ground truth
- `signal_generator.py` — Synthetic seismic/acoustic signal propagation, noise synthesis, and CSV/JSON export
- `generate_scenarios.py` — CLI script to generate Scenario A and Scenario B datasets into `generated_signals/`
- `signal_processing.py` — CSV loader, demeaning, and zero-phase SciPy Butterworth band-pass filtering
- `tdoa.py` — Normalized Cross-Correlation (NCC) pairwise TDOA estimation with physical lag bounds and periodicity safeguards
- `localization.py` — Nonlinear least-squares 3D TDOA trilateration solver (never reads `ground_truth.json`)
- `localization_evaluation.py` — Post-localization evaluation against `ground_truth.json`
- `detection_models.py` — Pydantic models and documented rule thresholds for Phase 4 detection
- `detection.py` — Multi-sensor detector & generator-decoy rejection (`POSSIBLE_BURIED_SOURCE`, `GENERATOR_NOISE`, `AMBIGUOUS_SIGNAL`, `NO_DETECTION`)
- `detection_evaluation.py` — Separate evaluation & 32-case benchmark suite (reads ground-truth labels for scoring only)
- `EVAL_REPORT.md` — Recorded Phase 4 synthetic evaluation metrics and analysis
- `test_main.py`, `test_signal_generator.py`, `test_localization.py`, `test_detection.py` — Automated test suites
- `requirements.txt` — Python dependencies (`fastapi`, `uvicorn`, `pydantic`, `numpy`, `scipy`, `httpx`, `pytest`)

## 1. Install Dependencies & Generate Scenarios

From `SUB-SURFACE` (PowerShell):

```powershell
.\.venv\Scripts\Activate.ps1
pip install -r backend\requirements.txt
python backend\generate_scenarios.py
```

## 2. Start the Backend Server

From inside `backend/`:

```powershell
cd backend
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

Interactive Swagger UI: `http://localhost:8000/docs`

## 3. Phase 4: Multi-Sensor Detection & Generator Decoy Rejection

### What Phase 4 Does
Analyzes all available sensor channels together using an explainable, rule-based pipeline without ever reading `ground_truth.json`:
1. Demeans and band-pass filters signals (`70–220 Hz` by default).
2. Computes per-channel RMS energy, dominant FFT frequencies, narrowband harmonic comb structure (`f0, 2*f0, 3*f0, ...`), and harmonic energy fraction.
3. Attenuates detected stationary narrowband harmonic lines with smooth Gaussian spectral notches so stationary generator hum does not masquerade as a buried source—while genuine buried transient pulses survive even when a generator is running nearby.
4. Estimates transient-burst SNR (96th-percentile 50 ms window RMS vs. median floor RMS), pairwise TDOA correlation quality, and 3D TDOA geometric consistency across sensors.

### Meanings of the Four Classifications
- `POSSIBLE_BURIED_SOURCE` — Multi-sensor transient bursts (`>= 3` active sensors above burst SNR & residual RMS thresholds) with `>= 4` valid cross-sensor TDOA pairs and consistent 3D TDOA geometry.
- `GENERATOR_NOISE` — Dominant narrowband stationary harmonic combs detected across `>= 2` sensors (`harmonic_energy_fraction >= 0.35`) with no coherent multi-sensor transient source after harmonic suppression.
- `AMBIGUOUS_SIGNAL` — Insufficient active channels (e.g., strong signal on only 1–2 sensors), partial/contradictory TDOA cues, or borderline transient bursts without multi-sensor confirmation.
- `NO_DETECTION` — Silent channels or stationary ambient/water noise with no coherent transient bursts and no dominant generator harmonic comb.

### Run the Detector (CLI)

```powershell
cd backend
..\.venv\Scripts\python.exe -c "from detection import detect_from_scenario_dir; print(detect_from_scenario_dir('generated_signals/scenario_a').model_dump_json(indent=2, exclude={'sensor_features', 'tdoa_estimates'}))"
```

### Run the Phase 4 Evaluation Suite (CLI)

```powershell
cd backend
..\.venv\Scripts\python.exe -c "from detection_evaluation import evaluate_detection_suite; print(evaluate_detection_suite().model_dump_json(indent=2, exclude={'case_results'}))"
```

### `POST /api/decoy-test` Request & Response Examples

Request body (`DecoyTestRequest`):
```json
{
  "scenario_id": "scenario_a",
  "apply_bandpass": true,
  "bandpass_low_hz": 70.0,
  "bandpass_high_hz": 220.0
}
```

Example response on `scenario_a`:
```json
{
  "scenario_name": "scenario_a",
  "classification": "POSSIBLE_BURIED_SOURCE",
  "confidence": 0.8723,
  "evidence_score": 0.7162,
  "estimated_position_m": {
    "x": 2.6172,
    "y": 5.1035,
    "z": -2.4159
  },
  "features": {
    "num_total_sensors": 5,
    "num_active_sensors": 5,
    "mean_rms_energy": 0.123405,
    "mean_bandpass_rms": 0.067362,
    "mean_residual_rms": 0.044286,
    "mean_snr_db": 10.9,
    "max_snr_db": 14.46,
    "sensors_above_snr_threshold": 5,
    "sensors_with_generator_harmonics": 0,
    "mean_harmonic_energy_fraction": 0.1843,
    "valid_tdoa_pairs": 10,
    "total_tdoa_pairs": 10,
    "mean_correlation_quality": 0.5885,
    "agreeing_sensors": 5,
    "tdoa_consistent": true,
    "tdoa_rms_residual_s": 5.065e-05
  },
  "reasons": [
    "5/5 sensors show transient burst SNR >= 6.5 dB after harmonic suppression.",
    "10/10 sensor pairs have valid cross-correlation (mean quality 0.59) with consistent 3D TDOA geometry."
  ],
  "warnings": []
}
```

Example response on `scenario_b`:
```json
{
  "scenario_name": "scenario_b",
  "classification": "GENERATOR_NOISE",
  "confidence": 0.9708,
  "evidence_score": 0.0125,
  "estimated_position_m": null,
  "features": {
    "num_total_sensors": 5,
    "num_active_sensors": 5,
    "mean_rms_energy": 0.230277,
    "mean_bandpass_rms": 0.118842,
    "mean_residual_rms": 0.01112,
    "mean_snr_db": 2.08,
    "max_snr_db": 2.26,
    "sensors_above_snr_threshold": 0,
    "sensors_with_generator_harmonics": 5,
    "mean_harmonic_energy_fraction": 0.9166,
    "valid_tdoa_pairs": 0,
    "total_tdoa_pairs": 10,
    "mean_correlation_quality": 0.1771,
    "agreeing_sensors": 0,
    "tdoa_consistent": false,
    "tdoa_rms_residual_s": null
  },
  "reasons": [
    "Stationary harmonic comb detected on 5/5 sensors (mean harmonic energy fraction 0.92).",
    "No coherent multi-sensor transient source remained after harmonic suppression."
  ],
  "warnings": []
}
```

## 4. Known Limitations
- **Synthetic validation only:** Rules and thresholds are evaluated on synthetic waveforms using a homogeneous-medium propagation model (`v = 500 m/s`), not field geophone recordings from real collapsed structures.
- **Band-pass and transient assumptions:** Buried sources are assumed to produce transient pulses with energy inside `70–220 Hz`; continuous narrowband survivor signals would be attenuated by stationary-line suppression.
- **Deep / very weak sources:** Low-amplitude signals buried deep enough for TDOA residuals to exceed `1.5 ms` can be downgraded to `AMBIGUOUS_SIGNAL` rather than `POSSIBLE_BURIED_SOURCE`.

## 5. Run All Automated Tests

From the project root:

```powershell
.\.venv\Scripts\python.exe -m pytest backend -v
```
