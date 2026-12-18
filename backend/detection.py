"""Phase 4 multi-sensor signal detection and generator decoy rejection.

Implements an explainable, rule-based multi-sensor detector that classifies
multi-channel geophone signals into one of:
- POSSIBLE_BURIED_SOURCE
- GENERATOR_NOISE
- AMBIGUOUS_SIGNAL
- NO_DETECTION

Key design principles:
1. Never reads `ground_truth.json` or any hidden evaluation labels.
2. Evaluates all available sensor channels together (a single sensor spike is
   never sufficient to declare POSSIBLE_BURIED_SOURCE).
3. Suppresses narrowband stationary harmonic lines (e.g., generator hum) using
   smooth Gaussian spectral notching before running cross-sensor TDOA and
   3D consistency checks, allowing real buried pulses to be separated from
   generator decoys even when both occur simultaneously.
"""

import math
from pathlib import Path
import numpy as np

try:
    from .detection_models import (
        DetectionClassification,
        DetectionFeatures,
        DetectionResult,
        DetectionThresholds,
        SensorFeatureSummary,
    )
    from .localization import localize_source_3d
    from .signal_models import Coordinates3D, SensorSpec, SensorWaveform
    from .signal_processing import (
        SignalProcessingError,
        load_scenario_signals,
        preprocess_waveforms,
        remove_mean,
    )
    from .tdoa import TDOAPairEstimate, estimate_all_tdoas
except ImportError:
    from detection_models import (
        DetectionClassification,
        DetectionFeatures,
        DetectionResult,
        DetectionThresholds,
        SensorFeatureSummary,
    )
    from localization import localize_source_3d
    from signal_models import Coordinates3D, SensorSpec, SensorWaveform
    from signal_processing import (
        SignalProcessingError,
        load_scenario_signals,
        preprocess_waveforms,
        remove_mean,
    )
    from tdoa import TDOAPairEstimate, estimate_all_tdoas


def _detect_narrowband_lines(
    demeaned: np.ndarray,
    sampling_frequency_hz: float,
    peak_ratio_threshold: float,
    min_freq_hz: float = 20.0,
    max_freq_hz: float = 400.0,
) -> tuple[list[float], float, float | None]:
    """Identify sharp stationary spectral lines and compute harmonic energy fraction.

    Returns:
        (detected_line_freqs_hz, harmonic_energy_fraction, dominant_freq_hz)
    """
    n_samples = len(demeaned)
    if n_samples < 32:
        return [], 0.0, None

    freqs = np.fft.rfftfreq(n_samples, d=1.0 / sampling_frequency_hz)
    spec = np.fft.rfft(demeaned)
    mag = np.abs(spec)
    power = mag ** 2
    total_power = float(np.sum(power))
    if total_power <= 1e-24:
        return [], 0.0, None

    dominant_idx = int(np.argmax(mag[1:])) + 1 if len(mag) > 1 else 0
    dominant_freq_hz = float(freqs[dominant_idx])

    df = float(freqs[1] - freqs[0]) if len(freqs) > 1 else 1.0
    outer_half_bins = max(8, int(round(15.0 / max(df, 1e-6))))
    guard_bins = max(2, int(round(2.5 / max(df, 1e-6))))

    detected_lines: list[float] = []
    harmonic_mask = np.zeros_like(freqs, dtype=bool)

    for idx in range(1, len(freqs)):
        freq = float(freqs[idx])
        if freq < min_freq_hz or freq > max_freq_hz:
            continue

        # Local peak check within +/- 2 bins
        nbr_lo = max(1, idx - 2)
        nbr_hi = min(len(freqs), idx + 3)
        if mag[idx] < float(np.max(mag[nbr_lo:nbr_hi])):
            continue

        # Background baseline from outer annular window (excluding +/- guard_bins)
        win_lo = max(1, idx - outer_half_bins)
        win_hi = min(len(freqs), idx + outer_half_bins + 1)
        left_side = mag[win_lo : max(win_lo, idx - guard_bins)]
        right_side = mag[min(win_hi, idx + guard_bins + 1) : win_hi]
        surround = np.concatenate([left_side, right_side])
        if surround.size == 0:
            continue

        local_median = float(np.median(surround)) + 1e-12
        if float(mag[idx]) / local_median >= peak_ratio_threshold:
            detected_lines.append(round(freq, 2))
            band = np.abs(freqs - freq) <= 3.5
            harmonic_mask |= band

    harmonic_energy_fraction = float(np.sum(power[harmonic_mask]) / total_power)
    return detected_lines, min(1.0, max(0.0, harmonic_energy_fraction)), dominant_freq_hz


def _count_harmonic_comb(line_freqs_hz: list[float]) -> int:
    """Count the largest harmonic series (f0, 2*f0, 3*f0, ...) among detected lines."""
    if not line_freqs_hz:
        return 0

    candidates: list[float] = []
    for freq in line_freqs_hz:
        for divisor in (1.0, 2.0, 3.0):
            f0 = freq / divisor
            if 25.0 <= f0 <= 120.0:
                candidates.append(f0)

    best_count = 0
    for f0 in candidates:
        matched_harmonics = 0
        for multiple in (1, 2, 3, 4):
            target = multiple * f0
            if any(abs(line - target) <= 3.0 for line in line_freqs_hz):
                matched_harmonics += 1
        if matched_harmonics > best_count:
            best_count = matched_harmonics

    return best_count


def _suppress_lines_smooth_notch(
    signal_arr: np.ndarray,
    sampling_frequency_hz: float,
    line_freqs_hz: list[float],
    sigma_hz: float = 2.0,
) -> np.ndarray:
    """Attenuate stationary narrowband lines using smooth Gaussian spectral notches."""
    if not line_freqs_hz or len(signal_arr) < 16:
        return signal_arr.copy()

    n_samples = len(signal_arr)
    freqs = np.fft.rfftfreq(n_samples, d=1.0 / sampling_frequency_hz)
    spec = np.fft.rfft(signal_arr)

    gain = np.ones_like(freqs, dtype=np.float64)
    for f_line in line_freqs_hz:
        gain *= 1.0 - np.exp(-0.5 * ((freqs - f_line) / sigma_hz) ** 2)

    return np.fft.irfft(spec * gain, n=n_samples)


def _estimate_burst_snr_db(
    values: np.ndarray,
    sampling_frequency_hz: float,
    window_s: float = 0.05,
    step_s: float = 0.025,
) -> float:
    """Estimate transient-burst SNR (dB) comparing peak window RMS to median floor RMS."""
    n_samples = len(values)
    trim = min(n_samples // 20, int(0.04 * sampling_frequency_hz))
    core = values[trim : n_samples - trim] if n_samples > 2 * trim + 16 else values

    win_len = max(8, int(round(window_s * sampling_frequency_hz)))
    step_len = max(4, int(round(step_s * sampling_frequency_hz)))

    if len(core) <= win_len:
        rms = float(np.sqrt(np.mean(core ** 2)))
        return 0.0 if rms <= 1e-12 else 3.0

    window_rms: list[float] = []
    for start in range(0, len(core) - win_len + 1, step_len):
        chunk = core[start : start + win_len]
        window_rms.append(float(np.sqrt(np.mean(chunk ** 2))))

    if not window_rms:
        return 0.0

    rms_arr = np.asarray(window_rms, dtype=np.float64)
    noise_floor = float(np.median(rms_arr))
    # Use the 96th percentile rather than the raw single-window max so isolated
    # random noise fluctuations do not mimic repeated buried transient knocks.
    burst_peak = float(np.percentile(rms_arr, 96))
    if noise_floor <= 1e-12:
        return 0.0 if burst_peak <= 1e-12 else 40.0

    snr_db = 20.0 * math.log10(max(burst_peak, 1e-12) / noise_floor)
    return max(0.0, snr_db)


def detect_buried_source(
    waveforms: list[SensorWaveform],
    sensors: list[SensorSpec],
    wave_velocity_mps: float,
    scenario_name: str = "unknown",
    thresholds: DetectionThresholds | None = None,
) -> DetectionResult:
    """Analyze all available sensor channels together and classify the scenario.

    Ground-truth coordinates and labels are never accepted or accessed here.
    """
    cfg = thresholds or DetectionThresholds()
    warnings: list[str] = []
    reasons: list[str] = []

    if not waveforms:
        raise SignalProcessingError("No sensor waveforms provided for detection.")

    # Step 1: Demean and optionally band-pass filter all channels
    demeaned_wfs = preprocess_waveforms(
        waveforms,
        demean=True,
        apply_bandpass=False,
    )
    if cfg.apply_bandpass:
        bandpass_wfs = preprocess_waveforms(
            waveforms,
            demean=True,
            apply_bandpass=True,
            low_hz=cfg.bandpass_low_hz,
            high_hz=cfg.bandpass_high_hz,
        )
    else:
        bandpass_wfs = demeaned_wfs

    sensor_features: list[SensorFeatureSummary] = []
    cleaned_wfs: list[SensorWaveform] = []

    for dm_wf, bp_wf in zip(demeaned_wfs, bandpass_wfs):
        dm_arr = np.asarray(dm_wf.amplitude, dtype=np.float64)
        bp_arr = np.asarray(bp_wf.amplitude, dtype=np.float64)

        if not (np.all(np.isfinite(dm_arr)) and np.all(np.isfinite(bp_arr))):
            warnings.append(f"Sensor {dm_wf.sensor_id} contains non-finite samples; marked inactive.")
            sensor_features.append(
                SensorFeatureSummary(
                    sensor_id=dm_wf.sensor_id,
                    is_active=False,
                    rms_energy=0.0,
                    bandpass_rms=0.0,
                    residual_rms=0.0,
                    estimated_snr_db=0.0,
                )
            )
            continue

        rms_energy = float(np.sqrt(np.mean(dm_arr ** 2)))
        bp_rms = float(np.sqrt(np.mean(bp_arr ** 2)))
        is_active = rms_energy >= cfg.min_active_rms and len(dm_arr) >= 32

        if not is_active:
            warnings.append(f"Sensor {dm_wf.sensor_id} is inactive or near-silent (RMS={rms_energy:.6f}).")
            sensor_features.append(
                SensorFeatureSummary(
                    sensor_id=dm_wf.sensor_id,
                    is_active=False,
                    rms_energy=round(rms_energy, 6),
                    bandpass_rms=round(bp_rms, 6),
                    residual_rms=0.0,
                    estimated_snr_db=0.0,
                )
            )
            continue

        lines_hz, harmonic_frac, dom_freq = _detect_narrowband_lines(
            dm_arr,
            sampling_frequency_hz=dm_wf.sampling_frequency_hz,
            peak_ratio_threshold=cfg.spectral_peak_ratio,
        )
        comb_count = _count_harmonic_comb(lines_hz)

        # Suppress detected narrowband stationary lines so generator harmonics
        # cannot masquerade as a buried source, while true transient pulses survive.
        cleaned_arr = _suppress_lines_smooth_notch(
            bp_arr,
            sampling_frequency_hz=bp_wf.sampling_frequency_hz,
            line_freqs_hz=lines_hz,
        )
        cleaned_arr = remove_mean(cleaned_arr)
        residual_rms = float(np.sqrt(np.mean(cleaned_arr ** 2)))
        burst_snr_db = _estimate_burst_snr_db(cleaned_arr, bp_wf.sampling_frequency_hz)

        crest_factor = (
            float(np.max(np.abs(cleaned_arr))) / max(residual_rms, 1e-12)
            if residual_rms > 1e-12
            else 0.0
        )
        excess_kurtosis = (
            float(np.mean((cleaned_arr / max(residual_rms, 1e-12)) ** 4)) - 3.0
            if residual_rms > 1e-12
            else 0.0
        )

        sensor_features.append(
            SensorFeatureSummary(
                sensor_id=dm_wf.sensor_id,
                is_active=True,
                rms_energy=round(rms_energy, 6),
                bandpass_rms=round(bp_rms, 6),
                residual_rms=round(residual_rms, 6),
                estimated_snr_db=round(burst_snr_db, 2),
                dominant_freq_hz=round(dom_freq, 2) if dom_freq is not None else None,
                harmonic_peaks_hz=lines_hz,
                harmonic_comb_count=comb_count,
                harmonic_energy_fraction=round(harmonic_frac, 4),
                crest_factor=round(crest_factor, 3),
                excess_kurtosis=round(excess_kurtosis, 3),
            )
        )
        cleaned_wfs.append(
            SensorWaveform(
                sensor_id=bp_wf.sensor_id,
                coordinates=bp_wf.coordinates,
                sampling_frequency_hz=bp_wf.sampling_frequency_hz,
                time_s=bp_wf.time_s.copy(),
                amplitude=cleaned_arr,
            )
        )

    active_summaries = [sf for sf in sensor_features if sf.is_active]
    num_total = len(sensors)
    num_active = len(active_summaries)

    # Compute cross-sensor TDOA and geometric consistency across active channels
    tdoa_estimates: list[TDOAPairEstimate] = []
    valid_pairs: list[TDOAPairEstimate] = []
    agreeing_sensors = 0
    tdoa_consistent = False
    tdoa_rms_residual_s: float | None = None
    estimated_pos: Coordinates3D | None = None

    if len(cleaned_wfs) >= 2:
        tdoa_estimates = estimate_all_tdoas(
            waveforms=cleaned_wfs,
            wave_velocity_mps=wave_velocity_mps,
            min_correlation=cfg.min_tdoa_correlation,
            min_periodicity_ratio=cfg.min_periodicity_ratio,
        )
        valid_pairs = [p for p in tdoa_estimates if p.is_valid]

        # Count sensors appearing in at least one valid pair (or >=2 when >=3 pairs exist)
        pair_participation: dict[str, int] = {wf.sensor_id: 0 for wf in cleaned_wfs}
        for pair in valid_pairs:
            pair_participation[pair.sensor_a] += 1
            pair_participation[pair.sensor_b] += 1
        min_links = 2 if len(valid_pairs) >= 3 else 1
        agreeing_sensors = sum(1 for count in pair_participation.values() if count >= min_links)

    required_valid_pairs = (
        cfg.min_valid_tdoa_pairs if len(cleaned_wfs) >= 4 else min(3, max(1, len(cleaned_wfs)))
    )

    if len(cleaned_wfs) >= 4 and len(valid_pairs) >= required_valid_pairs:
        active_specs = [s for s in sensors if any(wf.sensor_id == s.sensor_id for wf in cleaned_wfs)]
        loc_res = localize_source_3d(
            sensors=active_specs,
            tdoa_estimates=tdoa_estimates,
            wave_velocity_mps=wave_velocity_mps,
            min_valid_pairs=required_valid_pairs,
            max_rms_residual_s=cfg.max_tdoa_rms_residual_s,
        )
        tdoa_consistent = loc_res.success
        tdoa_rms_residual_s = loc_res.rms_residual_s
        estimated_pos = loc_res.estimated_position_m
    elif len(cleaned_wfs) == 3 and len(valid_pairs) == 3:
        # 3 sensors can verify triangle TDOA closure: tau_12 + tau_23 ≈ tau_13
        by_pair = {(p.sensor_a, p.sensor_b): p.tdoa_s for p in valid_pairs}
        s0, s1, s2 = cleaned_wfs[0].sensor_id, cleaned_wfs[1].sensor_id, cleaned_wfs[2].sensor_id
        closure_err = abs(by_pair[(s0, s1)] + by_pair[(s1, s2)] - by_pair[(s0, s2)])
        tdoa_rms_residual_s = round(closure_err, 8)
        tdoa_consistent = closure_err <= cfg.max_tdoa_rms_residual_s

    mean_rms = float(np.mean([sf.rms_energy for sf in active_summaries])) if active_summaries else 0.0
    mean_bp_rms = float(np.mean([sf.bandpass_rms for sf in active_summaries])) if active_summaries else 0.0
    mean_res_rms = float(np.mean([sf.residual_rms for sf in active_summaries])) if active_summaries else 0.0
    mean_snr = float(np.mean([sf.estimated_snr_db for sf in active_summaries])) if active_summaries else 0.0
    max_snr = float(np.max([sf.estimated_snr_db for sf in active_summaries])) if active_summaries else 0.0

    sensors_above_snr = sum(
        1
        for sf in active_summaries
        if sf.estimated_snr_db >= cfg.min_burst_snr_db and sf.residual_rms >= cfg.min_residual_rms
    )
    sensors_with_harmonics = sum(
        1
        for sf in active_summaries
        if sf.harmonic_comb_count >= 2
        and sf.harmonic_energy_fraction >= cfg.min_harmonic_energy_fraction
    )
    mean_harmonic_frac = (
        float(np.mean([sf.harmonic_energy_fraction for sf in active_summaries]))
        if active_summaries
        else 0.0
    )
    mean_corr_quality = (
        float(np.mean([p.correlation_quality for p in valid_pairs]))
        if valid_pairs
        else (float(np.max([p.correlation_quality for p in tdoa_estimates])) if tdoa_estimates else 0.0)
    )

    features = DetectionFeatures(
        num_total_sensors=num_total,
        num_active_sensors=num_active,
        mean_rms_energy=round(mean_rms, 6),
        mean_bandpass_rms=round(mean_bp_rms, 6),
        mean_residual_rms=round(mean_res_rms, 6),
        mean_snr_db=round(mean_snr, 2),
        max_snr_db=round(max_snr, 2),
        sensors_above_snr_threshold=sensors_above_snr,
        sensors_with_generator_harmonics=sensors_with_harmonics,
        mean_harmonic_energy_fraction=round(mean_harmonic_frac, 4),
        valid_tdoa_pairs=len(valid_pairs),
        total_tdoa_pairs=len(tdoa_estimates),
        mean_correlation_quality=round(mean_corr_quality, 4),
        agreeing_sensors=agreeing_sensors,
        tdoa_consistent=tdoa_consistent,
        tdoa_rms_residual_s=tdoa_rms_residual_s,
    )

    # -----------------------------------------------------------------------
    # Explainable multi-sensor classification rules
    # -----------------------------------------------------------------------
    classification: DetectionClassification
    confidence: float
    evidence_score: float

    # Rule 1: All or nearly all channels silent / insufficient data
    if num_active == 0:
        classification = "NO_DETECTION"
        confidence = 0.90
        evidence_score = 0.0
        reasons.append("No active sensor channels above minimum RMS threshold.")
        return DetectionResult(
            scenario_name=scenario_name,
            classification=classification,
            confidence=confidence,
            evidence_score=evidence_score,
            estimated_position_m=None,
            features=features,
            sensor_features=sensor_features,
            tdoa_estimates=tdoa_estimates,
            reasons=reasons,
            warnings=warnings,
        )

    if num_active < cfg.min_active_sensors:
        # One or two active sensors alone must never declare POSSIBLE_BURIED_SOURCE
        if sensors_with_harmonics >= 1 and max_snr < cfg.min_burst_snr_db:
            classification = "AMBIGUOUS_SIGNAL"
            confidence = 0.55
            evidence_score = 0.30
            reasons.append(
                f"Only {num_active}/{num_total} active sensors (minimum {cfg.min_active_sensors} required); "
                "partial harmonic activity cannot confirm source or array-wide decoy."
            )
        elif max_snr >= cfg.ambiguous_burst_snr_db or mean_rms >= cfg.min_active_rms * 50:
            classification = "AMBIGUOUS_SIGNAL"
            confidence = 0.50
            evidence_score = 0.35
            reasons.append(
                f"Signal activity observed on only {num_active}/{num_total} sensors; "
                "multi-sensor consensus requires at least 3 active channels."
            )
        else:
            classification = "NO_DETECTION"
            confidence = 0.70
            evidence_score = 0.05
            reasons.append(
                f"Only {num_active}/{num_total} active channels with low noise-floor energy."
            )
        return DetectionResult(
            scenario_name=scenario_name,
            classification=classification,
            confidence=confidence,
            evidence_score=evidence_score,
            estimated_position_m=None,
            features=features,
            sensor_features=sensor_features,
            tdoa_estimates=tdoa_estimates,
            reasons=reasons,
            warnings=warnings,
        )

    # Rule 2: Strong multi-sensor coherent transient buried source
    multi_sensor_transient = sensors_above_snr >= cfg.min_agreeing_sensors
    tdoa_consensus = (
        len(valid_pairs) >= required_valid_pairs
        and agreeing_sensors >= cfg.min_agreeing_sensors
        and tdoa_consistent
    )

    if multi_sensor_transient and tdoa_consensus:
        classification = "POSSIBLE_BURIED_SOURCE"
        snr_factor = min(1.0, mean_snr / 18.0)
        pair_factor = len(valid_pairs) / max(1, len(tdoa_estimates))
        evidence_score = round(
            max(0.0, min(1.0, 0.45 * mean_corr_quality + 0.30 * pair_factor + 0.25 * snr_factor)),
            4,
        )
        confidence = round(max(0.60, min(0.99, 0.55 + 0.45 * evidence_score)), 4)
        reasons.append(
            f"{sensors_above_snr}/{num_active} sensors show transient burst SNR >= {cfg.min_burst_snr_db:.1f} dB "
            f"after harmonic suppression."
        )
        reasons.append(
            f"{len(valid_pairs)}/{len(tdoa_estimates)} sensor pairs have valid cross-correlation "
            f"(mean quality {mean_corr_quality:.2f}) with consistent 3D TDOA geometry."
        )
        if sensors_with_harmonics >= cfg.min_sensors_with_harmonics:
            reasons.append(
                "Generator harmonic lines were also detected and notched out prior to TDOA confirmation."
            )
        return DetectionResult(
            scenario_name=scenario_name,
            classification=classification,
            confidence=confidence,
            evidence_score=evidence_score,
            estimated_position_m=estimated_pos,
            features=features,
            sensor_features=sensor_features,
            tdoa_estimates=tdoa_estimates,
            reasons=reasons,
            warnings=warnings,
        )

    # Rule 3: Stationary periodic generator decoy -> GENERATOR_NOISE
    # Triggered when harmonic combs dominate multiple sensors and there is no
    # strong multi-sensor transient evidence contradicting a pure decoy.
    generator_detected = (
        sensors_with_harmonics >= cfg.min_sensors_with_harmonics
        or mean_harmonic_frac >= cfg.min_harmonic_energy_fraction
    )
    strong_contradictory_cues = (
        sensors_above_snr >= 2 or len(valid_pairs) >= required_valid_pairs
    )
    if generator_detected and not strong_contradictory_cues:
        classification = "GENERATOR_NOISE"
        confidence = round(min(0.98, 0.65 + 0.35 * mean_harmonic_frac), 4)
        evidence_score = round(max(0.0, min(0.35, 0.15 * (1.0 - mean_harmonic_frac))), 4)
        reasons.append(
            f"Stationary harmonic comb detected on {sensors_with_harmonics}/{num_active} sensors "
            f"(mean harmonic energy fraction {mean_harmonic_frac:.2f})."
        )
        reasons.append(
            "No coherent multi-sensor transient source remained after harmonic suppression."
        )
        return DetectionResult(
            scenario_name=scenario_name,
            classification=classification,
            confidence=confidence,
            evidence_score=evidence_score,
            estimated_position_m=None,
            features=features,
            sensor_features=sensor_features,
            tdoa_estimates=tdoa_estimates,
            reasons=reasons,
            warnings=warnings,
        )

    # Rule 4: Contradictory or borderline evidence -> AMBIGUOUS_SIGNAL
    partial_tdoa_cues = len(valid_pairs) >= 1 and (
        len(valid_pairs) < required_valid_pairs or not tdoa_consistent
    )
    single_or_two_sensor_spike = 1 <= sensors_above_snr < cfg.min_agreeing_sensors
    borderline_transient = (
        sum(
            1
            for sf in active_summaries
            if sf.estimated_snr_db >= cfg.ambiguous_burst_snr_db
            and sf.residual_rms >= cfg.min_residual_rms
        )
        >= 2
    )

    if partial_tdoa_cues or single_or_two_sensor_spike or borderline_transient:
        classification = "AMBIGUOUS_SIGNAL"
        evidence_score = round(
            min(0.65, 0.25 + 0.20 * (sensors_above_snr / max(1, num_active)) + 0.20 * (len(valid_pairs) / max(1, len(tdoa_estimates)))),
            4,
        )
        confidence = round(0.55, 4)
        if single_or_two_sensor_spike:
            reasons.append(
                f"Only {sensors_above_snr}/{num_active} sensors exceeded burst SNR threshold; "
                "insufficient multi-sensor agreement to declare POSSIBLE_BURIED_SOURCE."
            )
        if partial_tdoa_cues:
            reasons.append(
                f"Partial or inconsistent TDOA evidence ({len(valid_pairs)}/{len(tdoa_estimates)} valid pairs, "
                f"consistent={tdoa_consistent})."
            )
        if borderline_transient and not single_or_two_sensor_spike:
            reasons.append(
                "Borderline transient bursts detected without full multi-sensor TDOA confirmation."
            )
        if sensors_with_harmonics >= cfg.min_sensors_with_harmonics:
            reasons.append(
                f"Stationary harmonic patterns detected on {sensors_with_harmonics}/{num_active} sensors alongside partial transient cues."
            )
        return DetectionResult(
            scenario_name=scenario_name,
            classification=classification,
            confidence=confidence,
            evidence_score=evidence_score,
            estimated_position_m=None,
            features=features,
            sensor_features=sensor_features,
            tdoa_estimates=tdoa_estimates,
            reasons=reasons,
            warnings=warnings,
        )

    # Rule 5: Stationary background/water noise or silence -> NO_DETECTION
    classification = "NO_DETECTION"
    confidence = 0.85
    evidence_score = round(min(0.20, 0.05 * (mean_snr / max(1.0, cfg.min_burst_snr_db))), 4)
    reasons.append(
        "No coherent multi-sensor transient bursts and no dominant generator harmonic comb detected."
    )
    return DetectionResult(
        scenario_name=scenario_name,
        classification=classification,
        confidence=confidence,
        evidence_score=evidence_score,
        estimated_position_m=None,
        features=features,
        sensor_features=sensor_features,
        tdoa_estimates=tdoa_estimates,
        reasons=reasons,
        warnings=warnings,
    )


def detect_from_scenario_dir(
    scenario_dir: Path | str,
    thresholds: DetectionThresholds | None = None,
) -> DetectionResult:
    """Load observable signals from a scenario directory and run multi-sensor detection."""
    loaded = load_scenario_signals(scenario_dir)
    return detect_buried_source(
        waveforms=loaded.waveforms,
        sensors=loaded.metadata.sensor_locations,
        wave_velocity_mps=loaded.metadata.wave_velocity_mps,
        scenario_name=loaded.metadata.scenario_name,
        thresholds=thresholds,
    )
