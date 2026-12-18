"""Automated tests for Phase 4 multi-sensor detection and generator decoy rejection."""

from pathlib import Path
import shutil
import numpy as np
from fastapi.testclient import TestClient

try:
    from .detection import detect_buried_source, detect_from_scenario_dir
    from .detection_evaluation import (
        build_phase4_benchmark_suite,
        evaluate_detection_suite,
        evaluate_exported_scenario_dir,
    )
    from .main import app
    from .sensor_config import (
        build_scenario_a_config,
        build_scenario_b_config,
        get_default_sensors,
    )
    from .signal_generator import generate_signals
    from .signal_models import (
        Coordinates3D,
        NoiseConfig,
        PropagationConfig,
        SensorWaveform,
        SimulationConfig,
        SourceConfig,
    )
except ImportError:
    from detection import detect_buried_source, detect_from_scenario_dir
    from detection_evaluation import (
        build_phase4_benchmark_suite,
        evaluate_detection_suite,
        evaluate_exported_scenario_dir,
    )
    from main import app
    from sensor_config import (
        build_scenario_a_config,
        build_scenario_b_config,
        get_default_sensors,
    )
    from signal_generator import generate_signals
    from signal_models import (
        Coordinates3D,
        NoiseConfig,
        PropagationConfig,
        SensorWaveform,
        SimulationConfig,
        SourceConfig,
    )

BACKEND_DIR = Path(__file__).resolve().parent
SCENARIO_A_DIR = BACKEND_DIR / "generated_signals" / "scenario_a"
SCENARIO_B_DIR = BACKEND_DIR / "generated_signals" / "scenario_b"
client = TestClient(app)


def test_detector_classifications_on_core_scenarios() -> None:
    """Verify classifications for source+bg, generator decoy, water, gen+water, and source+gen."""
    sensors = get_default_sensors()

    # 1. Buried source + background noise -> POSSIBLE_BURIED_SOURCE
    res_a = detect_from_scenario_dir(SCENARIO_A_DIR)
    assert res_a.classification == "POSSIBLE_BURIED_SOURCE"
    assert res_a.estimated_position_m is not None
    assert res_a.confidence > 0.6

    # 2. Empty rubble + generator noise -> GENERATOR_NOISE
    res_b = detect_from_scenario_dir(SCENARIO_B_DIR)
    assert res_b.classification == "GENERATOR_NOISE"
    assert res_b.estimated_position_m is None

    # 3. Empty rubble + water noise -> NO_DETECTION (never POSSIBLE_BURIED_SOURCE)
    water_cfg = SimulationConfig(
        scenario_name="empty_water",
        seed=601,
        sensors=sensors,
        source=SourceConfig(enabled=False, position=None, amplitude=0.0),
        noise=NoiseConfig(background_level=0.06, water_level=0.14, gaussian_level=0.03),
    )
    water_gen = generate_signals(water_cfg)
    water_det = detect_buried_source(
        water_gen.waveforms,
        water_gen.metadata.sensor_locations,
        water_gen.metadata.wave_velocity_mps,
        scenario_name="empty_water",
    )
    assert water_det.classification == "NO_DETECTION"

    # 4. Generator noise combined with water noise -> GENERATOR_NOISE
    gw_cfg = build_scenario_b_config(seed=701)
    gw_cfg.noise.water_level = 0.12
    gw_gen = generate_signals(gw_cfg)
    gw_det = detect_buried_source(
        gw_gen.waveforms,
        gw_gen.metadata.sensor_locations,
        gw_gen.metadata.wave_velocity_mps,
        scenario_name="gen_plus_water",
    )
    assert gw_det.classification == "GENERATOR_NOISE"

    # 5. Buried source combined with generator noise -> POSSIBLE_BURIED_SOURCE
    sg_cfg = build_scenario_a_config(seed=301)
    sg_cfg.noise.generator_level = 0.25
    sg_gen = generate_signals(sg_cfg)
    sg_det = detect_buried_source(
        sg_gen.waveforms,
        sg_gen.metadata.sensor_locations,
        sg_gen.metadata.wave_velocity_mps,
        scenario_name="source_plus_gen",
    )
    assert sg_det.classification == "POSSIBLE_BURIED_SOURCE"
    assert sg_det.estimated_position_m is not None


def test_single_strong_sensor_and_missing_channels_rejected() -> None:
    """Verify strong signal on one sensor alone never triggers POSSIBLE_BURIED_SOURCE."""
    base_gen = generate_signals(build_scenario_a_config(seed=42))

    # Keep G5's strong buried signal, zero out G1..G4 completely
    one_sensor_wfs = []
    for wf in base_gen.waveforms:
        if wf.sensor_id == "G5":
            one_sensor_wfs.append(wf)
        else:
            one_sensor_wfs.append(
                SensorWaveform(
                    sensor_id=wf.sensor_id,
                    coordinates=wf.coordinates,
                    sampling_frequency_hz=wf.sampling_frequency_hz,
                    time_s=wf.time_s.copy(),
                    amplitude=np.zeros_like(wf.amplitude),
                )
            )

    det_one = detect_buried_source(
        one_sensor_wfs,
        base_gen.metadata.sensor_locations,
        base_gen.metadata.wave_velocity_mps,
        scenario_name="single_sensor_spike",
    )
    assert det_one.classification == "AMBIGUOUS_SIGNAL"
    assert det_one.features.num_active_sensors == 1
    assert det_one.estimated_position_m is None

    # All sensors completely silent -> NO_DETECTION
    silent_wfs = [
        SensorWaveform(
            sensor_id=wf.sensor_id,
            coordinates=wf.coordinates,
            sampling_frequency_hz=wf.sampling_frequency_hz,
            time_s=wf.time_s.copy(),
            amplitude=np.zeros_like(wf.amplitude),
        )
        for wf in base_gen.waveforms
    ]
    det_silent = detect_buried_source(
        silent_wfs,
        base_gen.metadata.sensor_locations,
        base_gen.metadata.wave_velocity_mps,
        scenario_name="all_silent",
    )
    assert det_silent.classification == "NO_DETECTION"

    # 1 dead sensor + 4 working sensors with buried source still works with warning
    four_working_wfs = [
        SensorWaveform(
            sensor_id=wf.sensor_id,
            coordinates=wf.coordinates,
            sampling_frequency_hz=wf.sampling_frequency_hz,
            time_s=wf.time_s.copy(),
            amplitude=np.zeros_like(wf.amplitude),
        )
        if wf.sensor_id == "G1"
        else wf
        for wf in base_gen.waveforms
    ]
    det_four = detect_buried_source(
        four_working_wfs,
        base_gen.metadata.sensor_locations,
        base_gen.metadata.wave_velocity_mps,
        scenario_name="four_active_sensors",
    )
    assert det_four.classification == "POSSIBLE_BURIED_SOURCE"
    assert det_four.features.num_active_sensors == 4
    assert len(det_four.warnings) >= 1


def test_detector_never_reads_ground_truth(tmp_path: Path) -> None:
    """Prove detection.py and detection_models.py never access ground_truth.json."""
    for mod_name in ("detection.py", "detection_models.py"):
        src = (BACKEND_DIR / mod_name).read_text(encoding="utf-8")
        assert "localization_evaluation" not in src
        assert "load_ground_truth" not in src
        assert "GroundTruthEvaluation" not in src

    isolated = tmp_path / "scen_a_no_gt"
    shutil.copytree(SCENARIO_A_DIR, isolated)
    (isolated / "ground_truth.json").unlink()

    res = detect_from_scenario_dir(isolated)
    assert res.classification == "POSSIBLE_BURIED_SOURCE"


def test_phase4_benchmark_suite_size_and_metrics() -> None:
    """Verify >=15 positive and >=15 decoy/empty cases and strong benchmark metrics."""
    suite = build_phase4_benchmark_suite()
    pos_count = sum(1 for c in suite if c.expected_source_present)
    neg_count = sum(1 for c in suite if not c.expected_source_present)
    assert pos_count >= 15
    assert neg_count >= 15

    summary = evaluate_detection_suite(suite)
    assert summary.total_cases == len(suite)
    assert summary.precision >= 0.90
    assert summary.recall >= 0.85
    assert summary.false_alarm_rate <= 0.05
    assert len(summary.condition_breakdown) >= 6

    # Also evaluate saved Scenario A and Scenario B directories
    eval_a = evaluate_exported_scenario_dir(SCENARIO_A_DIR)
    eval_b = evaluate_exported_scenario_dir(SCENARIO_B_DIR)
    assert eval_a.outcome == "TP"
    assert eval_b.outcome == "TN"


def test_api_decoy_test_endpoint(tmp_path: Path) -> None:
    """Verify POST /api/decoy-test responses and error handling."""
    resp_a = client.post("/api/decoy-test", json={"scenario_id": "scenario_a"})
    assert resp_a.status_code == 200
    body_a = resp_a.json()
    assert body_a["classification"] == "POSSIBLE_BURIED_SOURCE"
    assert body_a["estimated_position_m"] is not None
    assert "features" in body_a
    assert len(body_a["sensor_features"]) == 5

    resp_b = client.post("/api/decoy-test", json={"scenario_id": "scenario_b"})
    assert resp_b.status_code == 200
    body_b = resp_b.json()
    assert body_b["classification"] == "GENERATOR_NOISE"
    assert body_b["estimated_position_m"] is None

    # Missing scenario returns 404 JSON
    resp_404 = client.post("/api/decoy-test", json={"scenario_id": "does_not_exist"})
    assert resp_404.status_code == 404

    # Path traversal rejected
    resp_422 = client.post("/api/decoy-test", json={"scenario_id": "../secret"})
    assert resp_422.status_code == 422

    resp_400 = client.post("/api/decoy-test", json={"scenario_dir": "../backend"})
    assert resp_400.status_code == 400

    # Malformed CSV returns 400 JSON
    bad_dir = tmp_path / "bad_decoy_csv"
    shutil.copytree(SCENARIO_A_DIR, bad_dir)
    (bad_dir / "G2.csv").write_text("bad,headers\n1,2\n", encoding="utf-8")
    resp_bad = client.post("/api/decoy-test", json={"scenario_dir": str(bad_dir)})
    assert resp_bad.status_code == 400
