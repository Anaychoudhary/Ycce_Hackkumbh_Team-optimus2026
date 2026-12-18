"""Automated tests for Phase 3 signal processing, TDOA, localization, evaluation, and /api/localize."""

import json
from pathlib import Path
import shutil
import numpy as np
import pytest
from fastapi.testclient import TestClient

try:
    from .localization import LocalizationResult, localize_source_3d
    from .localization_evaluation import evaluate_localization
    from .main import app
    from .sensor_config import build_scenario_a_config, get_default_sensors
    from .signal_generator import export_scenario, generate_signals
    from .signal_models import (
        Coordinates3D,
        GroundTruthEvaluation,
        NoiseConfig,
        PropagationConfig,
        SimulationConfig,
        SourceConfig,
    )
    from .signal_processing import (
        SignalProcessingError,
        load_scenario_signals,
        preprocess_waveforms,
        remove_mean,
    )
    from .tdoa import estimate_all_tdoas
except ImportError:
    from localization import LocalizationResult, localize_source_3d
    from localization_evaluation import evaluate_localization
    from main import app
    from sensor_config import build_scenario_a_config, get_default_sensors
    from signal_generator import export_scenario, generate_signals
    from signal_models import (
        Coordinates3D,
        GroundTruthEvaluation,
        NoiseConfig,
        PropagationConfig,
        SimulationConfig,
        SourceConfig,
    )
    from signal_processing import (
        SignalProcessingError,
        load_scenario_signals,
        preprocess_waveforms,
        remove_mean,
    )
    from tdoa import estimate_all_tdoas

BACKEND_DIR = Path(__file__).resolve().parent
SCENARIO_A_DIR = BACKEND_DIR / "generated_signals" / "scenario_a"
SCENARIO_B_DIR = BACKEND_DIR / "generated_signals" / "scenario_b"
client = TestClient(app)


def test_signal_loading_and_preprocessing(tmp_path: Path) -> None:
    """Verify CSV loading, demeaning, band-pass filtering, and preserved metadata."""
    res = generate_signals(build_scenario_a_config(seed=42))
    scen_dir = tmp_path / "scen_a"
    export_scenario(res, scen_dir)

    loaded = load_scenario_signals(scen_dir)
    assert len(loaded.waveforms) == 5
    assert [w.sensor_id for w in loaded.waveforms] == ["G1", "G2", "G3", "G4", "G5"]

    # Add an artificial DC offset to confirm remove_mean removes it cleanly
    shifted = loaded.waveforms[0].amplitude + 3.5
    assert abs(float(np.mean(remove_mean(shifted)))) < 1e-12

    demeaned_only = preprocess_waveforms(loaded.waveforms, demean=True, apply_bandpass=False)
    for orig, dm in zip(loaded.waveforms, demeaned_only):
        assert abs(float(np.mean(dm.amplitude))) < 1e-12

    processed = preprocess_waveforms(
        loaded.waveforms,
        demean=True,
        apply_bandpass=True,
        low_hz=70.0,
        high_hz=220.0,
    )
    assert len(processed) == 5
    for orig, proc in zip(loaded.waveforms, processed):
        assert proc.sensor_id == orig.sensor_id
        assert proc.coordinates == orig.coordinates
        assert proc.sampling_frequency_hz == orig.sampling_frequency_hz
        assert len(proc.amplitude) == len(orig.amplitude)
        assert abs(float(np.mean(proc.amplitude))) < 1e-3


def test_tdoa_estimation_on_scenario_a() -> None:
    """Verify pairwise TDOA estimation recovers valid delays on Scenario A."""
    loaded = load_scenario_signals(SCENARIO_A_DIR)
    processed = preprocess_waveforms(loaded.waveforms)
    tdoas = estimate_all_tdoas(processed, loaded.metadata.wave_velocity_mps)

    assert len(tdoas) == 10  # 5 choose 2 = 10 pairs
    valid_pairs = [p for p in tdoas if p.is_valid]
    assert len(valid_pairs) >= 8

    # G5 is closest to source, G2 is farthest -> signal arrives at G5 earlier than G2
    pair_g2_g5 = next(p for p in tdoas if p.sensor_a == "G2" and p.sensor_b == "G5")
    assert pair_g2_g5.is_valid
    assert pair_g2_g5.tdoa_s < 0.0
    assert pair_g2_g5.correlation_quality > 0.5


def test_localization_on_controlled_synthetic_example(tmp_path: Path) -> None:
    """Verify 3D localization recovers an arbitrary known synthetic source."""
    true_target = Coordinates3D(x=5.6, y=2.1, z=-1.8)
    cfg = SimulationConfig(
        scenario_name="controlled_test",
        sampling_frequency_hz=2000.0,
        duration_s=1.5,
        seed=99,
        sensors=get_default_sensors(),
        source=SourceConfig(
            enabled=True,
            position=true_target,
            pulse_times_s=[0.30, 0.85],
            carrier_freq_hz=130.0,
            pulse_decay_rate=20.0,
            amplitude=3.0,
        ),
        propagation=PropagationConfig(wave_velocity_mps=500.0, attenuation_alpha=0.05),
        noise=NoiseConfig(
            background_level=0.04,
            water_level=0.05,
            generator_level=0.0,
            gaussian_level=0.02,
        ),
    )
    generated = generate_signals(cfg)
    scen_dir = tmp_path / "controlled"
    export_scenario(generated, scen_dir)

    loaded = load_scenario_signals(scen_dir)
    processed = preprocess_waveforms(loaded.waveforms)
    tdoas = estimate_all_tdoas(processed, loaded.metadata.wave_velocity_mps)
    loc = localize_source_3d(
        sensors=loaded.metadata.sensor_locations,
        tdoa_estimates=tdoas,
        wave_velocity_mps=loaded.metadata.wave_velocity_mps,
    )

    assert loc.success is True
    assert loc.estimated_position_m is not None
    assert loc.confidence > 0.5

    eval_res = evaluate_localization(loc, scen_dir, error_threshold_m=0.25)
    assert eval_res.euclidean_error_m is not None
    assert eval_res.euclidean_error_m < 0.25
    assert eval_res.within_threshold is True


def test_ground_truth_not_accessed_by_processing_tdoa_or_localization(tmp_path: Path) -> None:
    """Prove signal_processing, tdoa, and localization never touch ground_truth.json."""
    # Static check: none of these modules import evaluation or ground-truth helpers
    for module_name in ("signal_processing.py", "tdoa.py", "localization.py"):
        source_text = (BACKEND_DIR / module_name).read_text(encoding="utf-8")
        assert "localization_evaluation" not in source_text
        assert "load_ground_truth" not in source_text
        assert "GroundTruthEvaluation" not in source_text

    # Dynamic check: copy Scenario A to tmp_path and DELETE ground_truth.json
    isolated_dir = tmp_path / "scenario_a_no_gt"
    shutil.copytree(SCENARIO_A_DIR, isolated_dir)
    (isolated_dir / "ground_truth.json").unlink()

    loaded = load_scenario_signals(isolated_dir)
    processed = preprocess_waveforms(loaded.waveforms)
    tdoas = estimate_all_tdoas(processed, loaded.metadata.wave_velocity_mps)
    loc = localize_source_3d(
        sensors=loaded.metadata.sensor_locations,
        tdoa_estimates=tdoas,
        wave_velocity_mps=loaded.metadata.wave_velocity_mps,
    )
    assert loc.success is True
    assert loc.estimated_position_m is not None


def test_evaluation_calculates_exact_error(tmp_path: Path) -> None:
    """Verify evaluation module computes exact Euclidean distance and threshold check."""
    mock_loc = LocalizationResult(
        success=True,
        estimated_position_m=Coordinates3D(x=1.0, y=2.0, z=-3.0),
        confidence=0.9,
        valid_tdoa_pairs=10,
        total_tdoa_pairs=10,
        rms_residual_s=0.0001,
    )
    mock_gt = GroundTruthEvaluation(
        scenario_name="unit_eval",
        source_present=True,
        ground_truth_source_coordinates_m=Coordinates3D(x=1.3, y=2.4, z=-3.0),
        source_depth_m=3.0,
    )

    # Distance = sqrt(0.3^2 + 0.4^2 + 0^2) = 0.5 m
    eval_pass = evaluate_localization(mock_loc, mock_gt, error_threshold_m=0.5)
    assert eval_pass.euclidean_error_m == pytest.approx(0.5, abs=1e-4)
    assert eval_pass.within_threshold is True

    eval_fail = evaluate_localization(mock_loc, mock_gt, error_threshold_m=0.3)
    assert eval_fail.within_threshold is False


def test_failure_handling_weak_signals_generator_noise_and_missing_files(
    tmp_path: Path,
) -> None:
    """Verify safe failure diagnostics for weak noise, Scenario B, and missing/invalid files."""
    # 1. Weak uncorrelated white Gaussian noise (no source)
    weak_cfg = SimulationConfig(
        scenario_name="weak_noise",
        sampling_frequency_hz=2000.0,
        duration_s=1.5,
        seed=7,
        sensors=get_default_sensors(),
        source=SourceConfig(enabled=False, position=None, amplitude=0.0),
        noise=NoiseConfig(
            background_level=0.0,
            water_level=0.0,
            generator_level=0.0,
            gaussian_level=0.01,
        ),
    )
    weak_res = generate_signals(weak_cfg)
    processed_weak = preprocess_waveforms(weak_res.waveforms)
    weak_tdoas = estimate_all_tdoas(processed_weak, weak_res.metadata.wave_velocity_mps)
    weak_loc = localize_source_3d(
        sensors=weak_res.metadata.sensor_locations,
        tdoa_estimates=weak_tdoas,
        wave_velocity_mps=weak_res.metadata.wave_velocity_mps,
    )
    assert weak_loc.success is False
    assert weak_loc.estimated_position_m is None
    assert len(weak_loc.diagnostics) > 0

    # 2. Scenario B (periodic generator hum, no buried source) should be rejected
    loaded_b = load_scenario_signals(SCENARIO_B_DIR)
    processed_b = preprocess_waveforms(loaded_b.waveforms)
    tdoas_b = estimate_all_tdoas(processed_b, loaded_b.metadata.wave_velocity_mps)
    loc_b = localize_source_3d(
        sensors=loaded_b.metadata.sensor_locations,
        tdoa_estimates=tdoas_b,
        wave_velocity_mps=loaded_b.metadata.wave_velocity_mps,
    )
    assert loc_b.success is False
    eval_b = evaluate_localization(loc_b, SCENARIO_B_DIR)
    assert eval_b.source_present is False
    assert eval_b.within_threshold is True  # Correctly rejected no-source scenario

    # 3. Missing scenario directory
    with pytest.raises(FileNotFoundError):
        load_scenario_signals(tmp_path / "does_not_exist")

    # 4. Malformed CSV file
    bad_dir = tmp_path / "bad_csv"
    shutil.copytree(SCENARIO_A_DIR, bad_dir)
    (bad_dir / "G1.csv").write_text("wrong_col\n123\n", encoding="utf-8")
    with pytest.raises(SignalProcessingError):
        load_scenario_signals(bad_dir)


def test_api_localize_endpoint() -> None:
    """Verify POST /api/localize works on Scenario A, Scenario B, and invalid inputs."""
    resp_a = client.post("/api/localize", json={"scenario_id": "scenario_a"})
    assert resp_a.status_code == 200
    body_a = resp_a.json()
    assert body_a["scenario_name"] == "scenario_a"
    assert body_a["success"] is True
    assert body_a["estimated_position_m"] is not None
    assert body_a["valid_tdoa_pairs"] >= 4
    assert len(body_a["tdoa_estimates"]) == 10

    # Scenario B returns success=False cleanly with diagnostics
    resp_b = client.post("/api/localize", json={"scenario_id": "scenario_b"})
    assert resp_b.status_code == 200
    body_b = resp_b.json()
    assert body_b["scenario_name"] == "scenario_b"
    assert body_b["success"] is False
    assert body_b["estimated_position_m"] is None

    # Missing scenario returns 404 JSON
    resp_missing = client.post("/api/localize", json={"scenario_id": "nonexistent_scen"})
    assert resp_missing.status_code == 404
    assert resp_missing.json()["error"] == "Request failed"

    # Path traversal attempt is rejected by validation (422)
    resp_traversal = client.post("/api/localize", json={"scenario_id": "../etc"})
    assert resp_traversal.status_code == 422

    # scenario_dir with '..' is rejected with 400
    resp_dir_traversal = client.post("/api/localize", json={"scenario_dir": "../backend"})
    assert resp_dir_traversal.status_code == 400
