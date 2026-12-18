"""Synthetic multi-channel seismic/acoustic signal generator for SUB-SURFACE.

Generates time-series waveforms for five virtual geophone sensors using a
simplified homogeneous-medium propagation model and configurable noise sources.

Physical assumptions (simplified model):
1. The rubble volume is treated as a homogeneous, isotropic effective medium
   with a single constant wave velocity (wave_velocity_mps).
2. Travel time from a buried point source to sensor i is tau_i = d_i / v,
   where d_i is the 3D Euclidean distance in metres.
3. Amplitude decays with distance via spherical-like spreading (1 / d) and
   exponential absorption exp(-alpha * d).
4. This simplified synthetic model is intended for algorithm prototyping and
   does NOT reproduce real seismic/acoustic propagation in wet reinforced
   concrete (no dispersion, multipath reflections, or scattering).
"""

import csv
import math
from pathlib import Path
import numpy as np

try:
    from .signal_models import (
        Coordinates3D,
        GeneratedScenarioResult,
        GroundTruthEvaluation,
        NoiseConfig,
        PropagationConfig,
        ScenarioMetadata,
        SensorWaveform,
        SimulationConfig,
        SourceConfig,
    )
except ImportError:
    from signal_models import (
        Coordinates3D,
        GeneratedScenarioResult,
        GroundTruthEvaluation,
        NoiseConfig,
        PropagationConfig,
        ScenarioMetadata,
        SensorWaveform,
        SimulationConfig,
        SourceConfig,
    )

PHYSICAL_ASSUMPTIONS_NOTE = (
    "Simplified synthetic homogeneous-medium model: straight-line 3D Euclidean "
    "distance, constant scalar wave velocity, 1/d geometric spreading, and "
    "exponential damping exp(-alpha * d). Does NOT represent real wave "
    "propagation in wet reinforced concrete."
)


def compute_distance_m(point_a: Coordinates3D, point_b: Coordinates3D) -> float:
    """Return 3D Euclidean distance in metres between two points."""
    dx = point_a.x - point_b.x
    dy = point_a.y - point_b.y
    dz = point_a.z - point_b.z
    return math.sqrt(dx * dx + dy * dy + dz * dz)


def compute_attenuation(distance_m: float, propagation: PropagationConfig) -> float:
    """Compute distance-dependent amplitude scaling factor."""
    effective_distance = max(distance_m, propagation.min_distance_m)
    spreading = (1.0 / effective_distance) if propagation.geometric_spreading else 1.0
    absorption = math.exp(-propagation.attenuation_alpha * distance_m)
    return spreading * absorption


def synthesize_source_waveform(
    time_s: np.ndarray,
    delay_s: float,
    attenuation: float,
    source: SourceConfig,
) -> np.ndarray:
    """Synthesize a repeatable damped sinusoidal pulse train at one sensor."""
    signal = np.zeros_like(time_s, dtype=np.float64)
    if not source.enabled or source.amplitude <= 0.0:
        return signal

    for pulse_start_s in source.pulse_times_s:
        dt = time_s - (pulse_start_s + delay_s)
        active = dt >= 0.0
        dt_active = dt[active]
        envelope = np.exp(-source.pulse_decay_rate * dt_active)
        carrier = np.sin(2.0 * np.pi * source.carrier_freq_hz * dt_active)
        signal[active] += source.amplitude * attenuation * envelope * carrier

    return signal


def _normalize_rms(values: np.ndarray) -> np.ndarray:
    """Scale an array to unit RMS (or return zeros if energy is zero)."""
    rms = float(np.sqrt(np.mean(values ** 2)))
    if rms <= 1e-12:
        return np.zeros_like(values, dtype=np.float64)
    return values / rms


def _bandlimited_noise(
    n_samples: int,
    sampling_frequency_hz: float,
    low_hz: float,
    high_hz: float,
    rng: np.random.Generator,
    pink_rolloff: bool = False,
) -> np.ndarray:
    """Generate deterministic band-limited noise via FFT frequency shaping."""
    white = rng.normal(0.0, 1.0, size=n_samples)
    spectrum = np.fft.rfft(white)
    freqs = np.fft.rfftfreq(n_samples, d=1.0 / sampling_frequency_hz)

    mask = (freqs >= low_hz) & (freqs <= high_hz)
    weights = np.zeros_like(freqs, dtype=np.float64)
    if pink_rolloff:
        weights[mask] = 1.0 / np.sqrt(np.maximum(freqs[mask], 1.0))
    else:
        weights[mask] = 1.0

    shaped = np.fft.irfft(spectrum * weights, n=n_samples)
    return _normalize_rms(shaped)


def generate_background_noise(
    n_samples: int,
    sampling_frequency_hz: float,
    rng: np.random.Generator,
) -> np.ndarray:
    """Low-frequency ambient structural/environmental rumble (2–45 Hz)."""
    return _bandlimited_noise(
        n_samples=n_samples,
        sampling_frequency_hz=sampling_frequency_hz,
        low_hz=2.0,
        high_hz=45.0,
        rng=rng,
        pink_rolloff=True,
    )


def generate_water_noise(
    n_samples: int,
    sampling_frequency_hz: float,
    rng: np.random.Generator,
) -> np.ndarray:
    """Broadband turbulent water/flood noise (150–850 Hz) with slow flow modulation."""
    flow_band = _bandlimited_noise(
        n_samples=n_samples,
        sampling_frequency_hz=sampling_frequency_hz,
        low_hz=150.0,
        high_hz=850.0,
        rng=rng,
        pink_rolloff=False,
    )
    slow_mod = _bandlimited_noise(
        n_samples=n_samples,
        sampling_frequency_hz=sampling_frequency_hz,
        low_hz=0.5,
        high_hz=3.5,
        rng=rng,
        pink_rolloff=False,
    )
    envelope = 1.0 + 0.35 * np.tanh(slow_mod)
    return _normalize_rms(flow_band * envelope)


def generate_generator_noise(
    time_s: np.ndarray,
    base_freq_hz: float,
    rng: np.random.Generator,
) -> np.ndarray:
    """Periodic mechanical noise simulating an active surface generator (harmonics)."""
    phases = rng.uniform(0.0, 2.0 * np.pi, size=4)
    harmonic_weights = (1.0, 0.55, 0.30, 0.15)
    hum = np.zeros_like(time_s, dtype=np.float64)

    for idx, weight in enumerate(harmonic_weights, start=1):
        hum += weight * np.sin(2.0 * np.pi * (idx * base_freq_hz) * time_s + phases[idx - 1])

    # Subtle low-frequency engine load wobble (~3 Hz)
    wobble_phase = float(rng.uniform(0.0, 2.0 * np.pi))
    hum *= 1.0 + 0.08 * np.sin(2.0 * np.pi * 3.0 * time_s + wobble_phase)
    return _normalize_rms(hum)


def generate_gaussian_noise(n_samples: int, rng: np.random.Generator) -> np.ndarray:
    """Uncorrelated zero-mean unit-variance white Gaussian sensor noise."""
    return rng.normal(0.0, 1.0, size=n_samples)


def _build_sensor_noise(
    time_s: np.ndarray,
    sampling_frequency_hz: float,
    noise_cfg: NoiseConfig,
    rng: np.random.Generator,
) -> np.ndarray:
    """Combine configured noise components for a single sensor channel."""
    n_samples = len(time_s)
    total_noise = np.zeros(n_samples, dtype=np.float64)

    if noise_cfg.background_level > 0.0:
        total_noise += noise_cfg.background_level * generate_background_noise(
            n_samples, sampling_frequency_hz, rng
        )
    if noise_cfg.water_level > 0.0:
        total_noise += noise_cfg.water_level * generate_water_noise(
            n_samples, sampling_frequency_hz, rng
        )
    if noise_cfg.generator_level > 0.0:
        total_noise += noise_cfg.generator_level * generate_generator_noise(
            time_s, noise_cfg.generator_base_freq_hz, rng
        )
    if noise_cfg.gaussian_level > 0.0:
        total_noise += noise_cfg.gaussian_level * generate_gaussian_noise(
            n_samples, rng
        )

    return total_noise


def generate_signals(config: SimulationConfig) -> GeneratedScenarioResult:
    """Generate multi-channel synthetic waveforms, metadata, and ground truth.

    Reproducibility is guaranteed when `config.seed` is fixed because all random
    sampling uses an isolated `np.random.default_rng(config.seed)`.
    """
    if config.source.enabled and config.source.position is None:
        raise ValueError("Source is enabled, so `source.position` must be provided.")

    n_samples = int(round(config.duration_s * config.sampling_frequency_hz))
    if n_samples <= 0:
        raise ValueError("duration_s * sampling_frequency_hz must produce at least 1 sample.")

    time_s = np.arange(n_samples, dtype=np.float64) / config.sampling_frequency_hz
    rng = np.random.default_rng(config.seed)

    clean_signals: list[np.ndarray] = []
    noise_channels: list[np.ndarray] = []
    true_distances_m: dict[str, float] = {}
    true_arrival_delays_s: dict[str, float] = {}

    for sensor in config.sensors:
        if config.source.enabled and config.source.position is not None:
            distance_m = compute_distance_m(sensor.coordinates, config.source.position)
            delay_s = distance_m / config.propagation.wave_velocity_mps
            attenuation = compute_attenuation(distance_m, config.propagation)
            clean = synthesize_source_waveform(time_s, delay_s, attenuation, config.source)
            true_distances_m[sensor.sensor_id] = round(distance_m, 6)
            true_arrival_delays_s[sensor.sensor_id] = round(delay_s, 8)
        else:
            clean = np.zeros(n_samples, dtype=np.float64)

        noise = _build_sensor_noise(time_s, config.sampling_frequency_hz, config.noise, rng)
        clean_signals.append(clean)
        noise_channels.append(noise)

    # Optional SNR calibration relative to the mean clean signal RMS across sensors.
    if config.noise.target_snr_db is not None and config.source.enabled:
        mean_signal_rms = float(
            np.mean([np.sqrt(np.mean(sig ** 2)) for sig in clean_signals])
        )
        mean_noise_rms = float(
            np.mean([np.sqrt(np.mean(ns ** 2)) for ns in noise_channels])
        )
        if mean_signal_rms > 1e-12:
            if mean_noise_rms <= 1e-12:
                # Fallback to unit Gaussian noise if all noise levels were zero.
                noise_channels = [
                    generate_gaussian_noise(n_samples, rng) for _ in config.sensors
                ]
                mean_noise_rms = float(
                    np.mean([np.sqrt(np.mean(ns ** 2)) for ns in noise_channels])
                )
            desired_noise_rms = mean_signal_rms / (10.0 ** (config.noise.target_snr_db / 20.0))
            scale = desired_noise_rms / mean_noise_rms
            noise_channels = [ns * scale for ns in noise_channels]

    waveforms: list[SensorWaveform] = []
    for sensor, clean, noise in zip(config.sensors, clean_signals, noise_channels):
        waveforms.append(
            SensorWaveform(
                sensor_id=sensor.sensor_id,
                coordinates=sensor.coordinates,
                sampling_frequency_hz=config.sampling_frequency_hz,
                time_s=time_s.copy(),
                amplitude=clean + noise,
            )
        )

    source_depth_m: float | None = None
    if config.source.enabled and config.source.position is not None:
        source_depth_m = round(max(0.0, -config.source.position.z), 6)

    waveform_files = [f"{sensor.sensor_id}.csv" for sensor in config.sensors]

    metadata = ScenarioMetadata(
        scenario_name=config.scenario_name,
        sampling_frequency_hz=config.sampling_frequency_hz,
        duration_s=config.duration_s,
        num_samples=n_samples,
        sensor_locations=config.sensors,
        source_depth_m=source_depth_m,
        wave_velocity_mps=config.propagation.wave_velocity_mps,
        noise_settings=config.noise,
        seed=config.seed,
        waveform_files=waveform_files,
        physical_assumptions=PHYSICAL_ASSUMPTIONS_NOTE,
    )

    ground_truth = GroundTruthEvaluation(
        scenario_name=config.scenario_name,
        source_present=config.source.enabled,
        ground_truth_source_coordinates_m=(
            config.source.position if config.source.enabled else None
        ),
        source_depth_m=source_depth_m,
        true_distances_m=true_distances_m,
        true_arrival_delays_s=true_arrival_delays_s,
    )

    return GeneratedScenarioResult(
        waveforms=waveforms,
        metadata=metadata,
        ground_truth=ground_truth,
    )


def export_scenario(
    result: GeneratedScenarioResult,
    output_dir: Path | str,
) -> dict[str, Path]:
    """Export per-sensor CSVs, combined CSV, metadata.json, and ground_truth.json.

    Ground-truth source coordinates are written strictly to `ground_truth.json`
    and never included in `metadata.json`.
    """
    target_dir = Path(output_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    exported_paths: dict[str, Path] = {}

    # 1. Write one CSV file per virtual geophone sensor.
    for waveform in result.waveforms:
        csv_path = target_dir / f"{waveform.sensor_id}.csv"
        with csv_path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(["time_s", "amplitude"])
            for t_val, amp_val in zip(waveform.time_s, waveform.amplitude):
                writer.writerow([f"{t_val:.6f}", f"{amp_val:.8f}"])
        exported_paths[f"{waveform.sensor_id}_csv"] = csv_path

    # 2. Write a combined multi-channel CSV for convenient inspection/plotting.
    combined_csv_path = target_dir / "all_sensors.csv"
    with combined_csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        header = ["time_s"] + [wf.sensor_id for wf in result.waveforms]
        writer.writerow(header)
        time_arr = result.waveforms[0].time_s
        for idx in range(len(time_arr)):
            row = [f"{time_arr[idx]:.6f}"] + [
                f"{wf.amplitude[idx]:.8f}" for wf in result.waveforms
            ]
            writer.writerow(row)
    exported_paths["all_sensors_csv"] = combined_csv_path

    # 3. Write observable metadata (without ground-truth source coordinates).
    metadata_path = target_dir / "metadata.json"
    metadata_path.write_text(result.metadata.model_dump_json(indent=2), encoding="utf-8")
    exported_paths["metadata_json"] = metadata_path

    # 4. Write ground-truth coordinates separately for Phase 3 evaluation only.
    ground_truth_path = target_dir / "ground_truth.json"
    ground_truth_path.write_text(
        result.ground_truth.model_dump_json(indent=2), encoding="utf-8"
    )
    exported_paths["ground_truth_json"] = ground_truth_path

    return exported_paths
