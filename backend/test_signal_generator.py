"""Automated tests for Phase 2 synthetic geophone signal generation.

Verifies:
- Five sensors are generated with 3D coordinates.
- All waveform arrays have equal lengths.
- All time and amplitude values are finite.
- Arrival delays vary according to sensor distance.
- Scenario A contains a buried source signal (with background and water noise).
- Scenario B contains generator noise and NO buried source.
- Generator output is reproducible with a fixed random seed.
- CSV export and metadata/ground-truth separation work properly.
"""

import csv
import json
from pathlib import Path
import numpy as np

try:
    from .sensor_config import build_scenario_a_config, build_scenario_b_config
    from .signal_generator import export_scenario, generate_signals
    from .signal_models import NoiseConfig
except ImportError:
    from sensor_config import build_scenario_a_config, build_scenario_b_config
    from signal_generator import export_scenario, generate_signals
    from signal_models import NoiseConfig


def test_five_sensors_equal_lengths_and_finite_values() -> None:
    """Verify five sensors are generated with equal-length, finite arrays."""
    for builder in (build_scenario_a_config, build_scenario_b_config):
        config = builder(seed=42)
        result = generate_signals(config)

        assert len(result.waveforms) == 5
        assert [wf.sensor_id for wf in result.waveforms] == ["G1", "G2", "G3", "G4", "G5"]

        expected_len = int(round(config.duration_s * config.sampling_frequency_hz))
        reference_time = result.waveforms[0].time_s

        for wf in result.waveforms:
            assert wf.sampling_frequency_hz == config.sampling_frequency_hz
            assert len(wf.time_s) == expected_len
            assert len(wf.amplitude) == expected_len
            assert np.all(np.isfinite(wf.time_s))
            assert np.all(np.isfinite(wf.amplitude))
            assert np.array_equal(wf.time_s, reference_time)


def test_arrival_delays_vary_with_sensor_distance() -> None:
    """Verify closer sensors receive the buried source earlier than farther sensors."""
    # 1. Exact noiseless check against analytical distance / wave_velocity
    noiseless_cfg = build_scenario_a_config(seed=42)
    noiseless_cfg.noise = NoiseConfig(
        background_level=0.0,
        water_level=0.0,
        generator_level=0.0,
        gaussian_level=0.0,
    )
    noiseless_res = generate_signals(noiseless_cfg)

    distances = noiseless_res.ground_truth.true_distances_m
    delays = noiseless_res.ground_truth.true_arrival_delays_s

    # G5 is closest (~3.40 m), G2 is farthest (~7.87 m)
    closest_id = min(distances, key=lambda sid: distances[sid])
    farthest_id = max(distances, key=lambda sid: distances[sid])
    assert closest_id == "G5"
    assert farthest_id == "G2"
    assert delays[closest_id] < delays[farthest_id]

    wf_map = {wf.sensor_id: wf for wf in noiseless_res.waveforms}
    closest_wf = wf_map[closest_id]
    farthest_wf = wf_map[farthest_id]

    # First arrival time above a small threshold must occur earlier on the closest sensor
    first_pulse_start = noiseless_cfg.source.pulse_times_s[0]
    threshold = 0.02
    closest_arrival_idx = int(np.argmax(np.abs(closest_wf.amplitude) > threshold))
    farthest_arrival_idx = int(np.argmax(np.abs(farthest_wf.amplitude) > threshold))
    assert closest_wf.time_s[closest_arrival_idx] < farthest_wf.time_s[farthest_arrival_idx]

    # Cross-correlation lag between farthest and closest waveform matches analytical TDOA
    corr = np.correlate(farthest_wf.amplitude, closest_wf.amplitude, mode="full")
    lags = np.arange(-(len(closest_wf.amplitude) - 1), len(closest_wf.amplitude))
    measured_lag_s = lags[int(np.argmax(corr))] / noiseless_cfg.sampling_frequency_hz
    expected_tdoa_s = delays[farthest_id] - delays[closest_id]
    assert abs(measured_lag_s - expected_tdoa_s) <= (1.0 / noiseless_cfg.sampling_frequency_hz)

    # Also verify noisy Scenario A preserves positive lag from closest to farthest sensor
    noisy_res = generate_signals(build_scenario_a_config(seed=42))
    noisy_map = {wf.sensor_id: wf for wf in noisy_res.waveforms}
    noisy_corr = np.correlate(
        noisy_map[farthest_id].amplitude,
        noisy_map[closest_id].amplitude,
        mode="full",
    )
    noisy_lag_s = lags[int(np.argmax(noisy_corr))] / noisy_res.metadata.sampling_frequency_hz
    assert abs(noisy_lag_s - expected_tdoa_s) <= 0.002


def test_scenario_a_contains_buried_source_signal() -> None:
    """Verify Scenario A includes the buried source waveform on top of background/water noise."""
    cfg_a = build_scenario_a_config(seed=42)
    res_a = generate_signals(cfg_a)

    # Generate identical noise configuration with source disabled
    cfg_noise_only = build_scenario_a_config(seed=42)
    cfg_noise_only.source.enabled = False
    res_noise_only = generate_signals(cfg_noise_only)

    assert res_a.ground_truth.source_present is True
    assert res_a.ground_truth.ground_truth_source_coordinates_m is not None
    assert cfg_a.noise.water_level > 0.0
    assert cfg_a.noise.background_level > 0.0
    assert cfg_a.noise.generator_level == 0.0

    # Peak amplitude and energy in Scenario A must significantly exceed noise-only baseline
    for wf_a, wf_noise in zip(res_a.waveforms, res_noise_only.waveforms):
        diff = wf_a.amplitude - wf_noise.amplitude
        assert np.max(np.abs(diff)) > 0.15
        assert np.max(np.abs(wf_a.amplitude)) > np.std(wf_noise.amplitude) * 3.0


def test_scenario_b_has_generator_noise_and_no_buried_source() -> None:
    """Verify Scenario B has generator noise and zero buried source contribution."""
    cfg_b = build_scenario_b_config(seed=42)
    res_b = generate_signals(cfg_b)

    assert res_b.ground_truth.source_present is False
    assert res_b.ground_truth.ground_truth_source_coordinates_m is None
    assert res_b.ground_truth.true_distances_m == {}
    assert res_b.ground_truth.true_arrival_delays_s == {}
    assert res_b.metadata.source_depth_m is None
    assert cfg_b.noise.generator_level > 0.0

    # Even if a dummy source position were supplied while enabled=False, output is unchanged
    cfg_b_dummy_pos = build_scenario_b_config(seed=42)
    cfg_b_dummy_pos.source.position = build_scenario_a_config().source.position
    res_b_dummy_pos = generate_signals(cfg_b_dummy_pos)
    for wf1, wf2 in zip(res_b.waveforms, res_b_dummy_pos.waveforms):
        assert np.array_equal(wf1.amplitude, wf2.amplitude)

    # Dominant spectral peak should sit near the 50 Hz generator fundamental (or harmonics)
    wf0 = res_b.waveforms[0]
    freqs = np.fft.rfftfreq(len(wf0.amplitude), d=1.0 / wf0.sampling_frequency_hz)
    magnitudes = np.abs(np.fft.rfft(wf0.amplitude))
    dominant_freq_hz = float(freqs[int(np.argmax(magnitudes))])
    assert abs(dominant_freq_hz - cfg_b.noise.generator_base_freq_hz) <= 1.0


def test_reproducibility_with_fixed_seed() -> None:
    """Verify identical seeds yield identical waveforms and different seeds differ."""
    res_1 = generate_signals(build_scenario_a_config(seed=123))
    res_2 = generate_signals(build_scenario_a_config(seed=123))
    res_other = generate_signals(build_scenario_a_config(seed=999))

    for wf1, wf2, wf_other in zip(res_1.waveforms, res_2.waveforms, res_other.waveforms):
        assert np.array_equal(wf1.time_s, wf2.time_s)
        assert np.array_equal(wf1.amplitude, wf2.amplitude)
        assert not np.array_equal(wf1.amplitude, wf_other.amplitude)


def test_target_snr_db_adjusts_noise_level() -> None:
    """Verify target_snr_db scales noise relative to clean source signal RMS."""
    low_snr_cfg = build_scenario_a_config(seed=7)
    low_snr_cfg.noise.target_snr_db = 3.0

    high_snr_cfg = build_scenario_a_config(seed=7)
    high_snr_cfg.noise.target_snr_db = 20.0

    low_res = generate_signals(low_snr_cfg)
    high_res = generate_signals(high_snr_cfg)

    # Higher SNR should have lower overall variance (closer to clean signal)
    low_var = float(np.mean([np.var(wf.amplitude) for wf in low_res.waveforms]))
    high_var = float(np.mean([np.var(wf.amplitude) for wf in high_res.waveforms]))
    assert low_var > high_var


def test_csv_export_and_ground_truth_separation(tmp_path: Path) -> None:
    """Verify CSV files, metadata.json, and separate ground_truth.json are written cleanly."""
    res_a = generate_signals(build_scenario_a_config(seed=42))
    exported = export_scenario(res_a, tmp_path / "scenario_a")

    # Check per-sensor CSVs
    for sensor_id in ("G1", "G2", "G3", "G4", "G5"):
        csv_path = exported[f"{sensor_id}_csv"]
        assert csv_path.exists()
        with csv_path.open("r", encoding="utf-8") as handle:
            rows = list(csv.reader(handle))
        assert rows[0] == ["time_s", "amplitude"]
        assert len(rows) == res_a.metadata.num_samples + 1

    # Check combined CSV
    all_csv = exported["all_sensors_csv"]
    assert all_csv.exists()
    with all_csv.open("r", encoding="utf-8") as handle:
        all_rows = list(csv.reader(handle))
    assert all_rows[0] == ["time_s", "G1", "G2", "G3", "G4", "G5"]
    assert len(all_rows) == res_a.metadata.num_samples + 1

    # Check metadata.json excludes ground-truth coordinates
    metadata_dict = json.loads(exported["metadata_json"].read_text(encoding="utf-8"))
    assert metadata_dict["sampling_frequency_hz"] == 2000.0
    assert metadata_dict["wave_velocity_mps"] == 500.0
    assert metadata_dict["source_depth_m"] == 2.4
    assert len(metadata_dict["sensor_locations"]) == 5
    assert "ground_truth_source_coordinates_m" not in metadata_dict

    # Check ground_truth.json holds true source coordinates separately
    gt_dict = json.loads(exported["ground_truth_json"].read_text(encoding="utf-8"))
    assert gt_dict["source_present"] is True
    assert gt_dict["ground_truth_source_coordinates_m"] == {"x": 2.6, "y": 5.1, "z": -2.4}
