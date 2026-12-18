"""Phase 3 Time Difference of Arrival (TDOA) estimation for SUB-SURFACE.

Method:
- Computes Normalized Cross-Correlation (NCC) between every unordered pair of
  preprocessed sensor waveforms using `scipy.signal.correlate`.
- Restricts the lag search window to physically plausible propagation delays
  bounded by sensor separation divided by `wave_velocity_mps`.
- Refines discrete integer-sample peaks using 3-point parabolic interpolation.
- Sign convention: `tdoa_s = tau_b - tau_a` (positive means arrival at sensor_b
  occurred after sensor_a).

Safeguards against weak or ambiguous correlations:
1. Minimum RMS energy check on both channels.
2. Minimum normalized correlation peak threshold (`min_correlation`).
3. Far-lag periodicity/ambiguity check comparing the physical-window peak
   against secondary peaks at larger lags (rejects stationary periodic
   machinery hum such as Scenario B's generator noise).

IMPORTANT: Ground-truth arrival times are never used here.
"""

import math
import numpy as np
from pydantic import BaseModel, Field
from scipy import signal as scipy_signal

try:
    from .signal_models import Coordinates3D, SensorWaveform
except ImportError:
    from signal_models import Coordinates3D, SensorWaveform


class TDOAPairEstimate(BaseModel):
    """Estimated arrival-time difference and quality metrics for one sensor pair."""

    sensor_a: str
    sensor_b: str
    tdoa_s: float = Field(..., description="Estimated tau_b - tau_a in seconds")
    correlation_quality: float = Field(
        ...,
        ge=-1.0,
        le=1.0,
        description="Normalized cross-correlation peak in [-1, 1]",
    )
    periodicity_ratio: float | None = Field(
        default=None,
        description="Ratio of physical-window peak to far-lag secondary peak",
    )
    max_physical_delay_s: float = Field(
        ...,
        description="Physical upper bound |tau_b - tau_a| <= d(a, b) / v",
    )
    is_valid: bool
    reason: str


def _euclidean_distance(a: Coordinates3D, b: Coordinates3D) -> float:
    """Return 3D Euclidean distance in metres between two coordinates."""
    return math.sqrt((a.x - b.x) ** 2 + (a.y - b.y) ** 2 + (a.z - b.z) ** 2)


def _parabolic_peak_offset(values: np.ndarray, peak_idx: int) -> float:
    """Return sub-sample offset in [-0.5, 0.5] around a local discrete peak."""
    if peak_idx <= 0 or peak_idx >= len(values) - 1:
        return 0.0
    y_left = float(values[peak_idx - 1])
    y_center = float(values[peak_idx])
    y_right = float(values[peak_idx + 1])
    denom = y_left - 2.0 * y_center + y_right
    if abs(denom) <= 1e-12:
        return 0.0
    offset = 0.5 * (y_left - y_right) / denom
    return max(-0.5, min(0.5, offset))


def estimate_pair_tdoa(
    waveform_a: SensorWaveform,
    waveform_b: SensorWaveform,
    wave_velocity_mps: float,
    min_correlation: float = 0.30,
    min_periodicity_ratio: float = 1.25,
    min_rms: float = 1e-9,
) -> TDOAPairEstimate:
    """Estimate TDOA (`tau_b - tau_a`) between two sensor waveforms via NCC."""
    if wave_velocity_mps <= 0.0:
        raise ValueError("wave_velocity_mps must be positive.")
    if waveform_a.sampling_frequency_hz != waveform_b.sampling_frequency_hz:
        raise ValueError("Sensor waveforms must share the same sampling frequency.")

    fs = waveform_a.sampling_frequency_hz
    sig_a = np.asarray(waveform_a.amplitude, dtype=np.float64)
    sig_b = np.asarray(waveform_b.amplitude, dtype=np.float64)

    pair_distance_m = _euclidean_distance(waveform_a.coordinates, waveform_b.coordinates)
    max_physical_delay_s = pair_distance_m / wave_velocity_mps
    max_lag_samples = int(math.ceil(max_physical_delay_s * fs)) + 2

    rms_a = float(np.sqrt(np.mean(sig_a ** 2)))
    rms_b = float(np.sqrt(np.mean(sig_b ** 2)))
    if rms_a < min_rms or rms_b < min_rms:
        return TDOAPairEstimate(
            sensor_a=waveform_a.sensor_id,
            sensor_b=waveform_b.sensor_id,
            tdoa_s=0.0,
            correlation_quality=0.0,
            periodicity_ratio=None,
            max_physical_delay_s=round(max_physical_delay_s, 6),
            is_valid=False,
            reason="Signal RMS too low (near-silent channel).",
        )

    norm_denom = float(np.linalg.norm(sig_a) * np.linalg.norm(sig_b))
    if norm_denom <= 1e-15:
        return TDOAPairEstimate(
            sensor_a=waveform_a.sensor_id,
            sensor_b=waveform_b.sensor_id,
            tdoa_s=0.0,
            correlation_quality=0.0,
            periodicity_ratio=None,
            max_physical_delay_s=round(max_physical_delay_s, 6),
            is_valid=False,
            reason="Zero signal norm encountered.",
        )

    # correlate(sig_b, sig_a): peak at positive lag means sig_b arrives after sig_a.
    ncc = scipy_signal.correlate(sig_b, sig_a, mode="full") / norm_denom
    lags = scipy_signal.correlation_lags(len(sig_b), len(sig_a), mode="full")

    in_window = np.abs(lags) <= max_lag_samples
    ncc_win = ncc[in_window]
    lags_win = lags[in_window]

    peak_idx = int(np.argmax(ncc_win))
    peak_corr = float(ncc_win[peak_idx])
    sub_offset = _parabolic_peak_offset(ncc_win, peak_idx)
    estimated_lag_samples = float(lags_win[peak_idx]) + sub_offset
    tdoa_s = estimated_lag_samples / fs

    # Safeguard 1: Minimum correlation quality
    if peak_corr < min_correlation:
        return TDOAPairEstimate(
            sensor_a=waveform_a.sensor_id,
            sensor_b=waveform_b.sensor_id,
            tdoa_s=round(tdoa_s, 8),
            correlation_quality=round(peak_corr, 4),
            periodicity_ratio=None,
            max_physical_delay_s=round(max_physical_delay_s, 6),
            is_valid=False,
            reason=(
                f"Weak cross-correlation peak ({peak_corr:.3f} < {min_correlation:.2f})."
            ),
        )

    # Safeguard 2: Reject stationary periodic signals (e.g., generator harmonics)
    # by checking whether far-lag correlations match the physical-window peak.
    far_min = max(max_lag_samples + int(0.02 * fs), int(0.05 * fs))
    far_max = min(len(sig_a) // 2, int(0.25 * fs))
    periodicity_ratio: float | None = None

    if far_max > far_min + 10:
        far_mask = (np.abs(lags) >= far_min) & (np.abs(lags) <= far_max)
        if np.any(far_mask):
            far_peak = float(np.max(ncc[far_mask]))
            periodicity_ratio = peak_corr / max(far_peak, 1e-6)
            if far_peak >= 0.20 and periodicity_ratio < min_periodicity_ratio:
                return TDOAPairEstimate(
                    sensor_a=waveform_a.sensor_id,
                    sensor_b=waveform_b.sensor_id,
                    tdoa_s=round(tdoa_s, 8),
                    correlation_quality=round(peak_corr, 4),
                    periodicity_ratio=round(periodicity_ratio, 3),
                    max_physical_delay_s=round(max_physical_delay_s, 6),
                    is_valid=False,
                    reason=(
                        "Ambiguous periodic correlation "
                        f"(peak/far-lag ratio {periodicity_ratio:.2f} < {min_periodicity_ratio:.2f}; "
                        "likely stationary machinery noise)."
                    ),
                )

    return TDOAPairEstimate(
        sensor_a=waveform_a.sensor_id,
        sensor_b=waveform_b.sensor_id,
        tdoa_s=round(tdoa_s, 8),
        correlation_quality=round(peak_corr, 4),
        periodicity_ratio=round(periodicity_ratio, 3) if periodicity_ratio is not None else None,
        max_physical_delay_s=round(max_physical_delay_s, 6),
        is_valid=True,
        reason="OK",
    )


def estimate_all_tdoas(
    waveforms: list[SensorWaveform],
    wave_velocity_mps: float,
    min_correlation: float = 0.30,
    min_periodicity_ratio: float = 1.25,
    min_rms: float = 1e-9,
) -> list[TDOAPairEstimate]:
    """Compute pairwise TDOA estimates across all unordered pairs of sensors."""
    if len(waveforms) < 2:
        raise ValueError("At least two sensor waveforms are required to estimate TDOA.")

    estimates: list[TDOAPairEstimate] = []
    for i in range(len(waveforms)):
        for j in range(i + 1, len(waveforms)):
            estimates.append(
                estimate_pair_tdoa(
                    waveform_a=waveforms[i],
                    waveform_b=waveforms[j],
                    wave_velocity_mps=wave_velocity_mps,
                    min_correlation=min_correlation,
                    min_periodicity_ratio=min_periodicity_ratio,
                    min_rms=min_rms,
                )
            )
    return estimates
