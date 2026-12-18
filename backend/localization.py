"""Phase 3 3D least-squares TDOA source localization for SUB-SURFACE.

Uses only:
- Observable sensor 3D coordinates
- Estimated pairwise TDOAs and correlation quality scores
- Wave velocity from observable scenario metadata

IMPORTANT: Ground-truth source coordinates are NEVER accessed or accepted here.
"""

import math
import numpy as np
from pydantic import BaseModel, Field
from scipy import optimize

try:
    from .signal_models import Coordinates3D, SensorSpec
    from .tdoa import TDOAPairEstimate
except ImportError:
    from signal_models import Coordinates3D, SensorSpec
    from tdoa import TDOAPairEstimate


class LocalizationResult(BaseModel):
    """Output of the 3D TDOA least-squares localization solver."""

    success: bool
    estimated_position_m: Coordinates3D | None = None
    confidence: float = Field(..., ge=0.0, le=1.0)
    valid_tdoa_pairs: int
    total_tdoa_pairs: int
    rms_residual_s: float | None = None
    diagnostics: list[str] = Field(default_factory=list)


def _compute_initial_guesses(
    sensor_map: dict[str, np.ndarray],
    valid_pairs: list[TDOAPairEstimate],
) -> list[np.ndarray]:
    """Generate deterministic multi-start guesses from observable sensor geometry."""
    coords = np.array(list(sensor_map.values()), dtype=np.float64)
    centroid = np.mean(coords, axis=0)
    min_z = float(np.min(coords[:, 2]))

    # Score each sensor by how often signals arrive there first (from TDOAs only).
    arrival_scores: dict[str, float] = {sid: 0.0 for sid in sensor_map}
    for pair in valid_pairs:
        # tdoa_s = tau_b - tau_a > 0 => sensor_a received signal earlier than sensor_b
        arrival_scores[pair.sensor_a] -= pair.tdoa_s
        arrival_scores[pair.sensor_b] += pair.tdoa_s

    earliest_sid = min(arrival_scores, key=lambda sid: arrival_scores[sid])
    earliest_pos = sensor_map[earliest_sid]

    return [
        np.array([centroid[0], centroid[1], min_z - 1.5], dtype=np.float64),
        np.array([centroid[0], centroid[1], min_z - 3.5], dtype=np.float64),
        np.array([earliest_pos[0], earliest_pos[1], earliest_pos[2] - 2.0], dtype=np.float64),
    ]


def localize_source_3d(
    sensors: list[SensorSpec],
    tdoa_estimates: list[TDOAPairEstimate],
    wave_velocity_mps: float,
    min_valid_pairs: int = 4,
    max_rms_residual_s: float = 0.001,
) -> LocalizationResult:
    """Estimate 3D source coordinates (x, y, z) using nonlinear least squares.

    Minimizes weighted differences between predicted TDOAs
    `(||p - p_b|| - ||p - p_a||) / v` and estimated pairwise TDOAs.
    """
    if wave_velocity_mps <= 0.0:
        raise ValueError("wave_velocity_mps must be positive.")

    sensor_map: dict[str, np.ndarray] = {
        s.sensor_id: np.array(
            [s.coordinates.x, s.coordinates.y, s.coordinates.z], dtype=np.float64
        )
        for s in sensors
    }

    valid_pairs = [
        pair
        for pair in tdoa_estimates
        if pair.is_valid and pair.sensor_a in sensor_map and pair.sensor_b in sensor_map
    ]
    total_pairs = len(tdoa_estimates)
    diagnostics: list[str] = []

    if len(valid_pairs) < min_valid_pairs:
        rejected_reasons = list(
            dict.fromkeys(pair.reason for pair in tdoa_estimates if not pair.is_valid)
        )
        diagnostics.append(
            f"Insufficient valid TDOA pairs: {len(valid_pairs)}/{total_pairs} "
            f"(minimum required: {min_valid_pairs})."
        )
        for reason in rejected_reasons:
            diagnostics.append(f"Pair filter detail: {reason}")

        return LocalizationResult(
            success=False,
            estimated_position_m=None,
            confidence=0.0,
            valid_tdoa_pairs=len(valid_pairs),
            total_tdoa_pairs=total_pairs,
            rms_residual_s=None,
            diagnostics=diagnostics,
        )

    coords_arr = np.array(list(sensor_map.values()), dtype=np.float64)
    min_xyz = np.min(coords_arr, axis=0)
    max_xyz = np.max(coords_arr, axis=0)
    span = max(float(max_xyz[0] - min_xyz[0]), float(max_xyz[1] - min_xyz[1]), 10.0)
    lower_bounds = np.array(
        [min_xyz[0] - span, min_xyz[1] - span, min_xyz[2] - 3.0 * span],
        dtype=np.float64,
    )
    upper_bounds = np.array(
        [max_xyz[0] + span, max_xyz[1] + span, max_xyz[2] + 1.0],
        dtype=np.float64,
    )

    def weighted_residuals(candidate: np.ndarray) -> np.ndarray:
        res = []
        for pair in valid_pairs:
            d_a = float(np.linalg.norm(candidate - sensor_map[pair.sensor_a]))
            d_b = float(np.linalg.norm(candidate - sensor_map[pair.sensor_b]))
            predicted_tdoa = (d_b - d_a) / wave_velocity_mps
            weight = max(0.1, pair.correlation_quality)
            res.append(weight * (predicted_tdoa - pair.tdoa_s))
        return np.asarray(res, dtype=np.float64)

    best_solution: optimize.OptimizeResult | None = None
    for x0 in _compute_initial_guesses(sensor_map, valid_pairs):
        clipped_x0 = np.clip(x0, lower_bounds + 1e-3, upper_bounds - 1e-3)
        sol = optimize.least_squares(
            weighted_residuals,
            clipped_x0,
            bounds=(lower_bounds, upper_bounds),
            method="trf",
        )
        if best_solution is None or sol.cost < best_solution.cost:
            best_solution = sol

    assert best_solution is not None
    est_xyz = best_solution.x

    # Compute unweighted TDOA RMS residual in seconds for physical diagnostics
    raw_residuals = []
    for pair in valid_pairs:
        d_a = float(np.linalg.norm(est_xyz - sensor_map[pair.sensor_a]))
        d_b = float(np.linalg.norm(est_xyz - sensor_map[pair.sensor_b]))
        raw_residuals.append((d_b - d_a) / wave_velocity_mps - pair.tdoa_s)
    rms_residual_s = float(np.sqrt(np.mean(np.square(raw_residuals))))

    if not best_solution.success:
        diagnostics.append(f"Least-squares optimizer did not converge: {best_solution.message}")
        return LocalizationResult(
            success=False,
            estimated_position_m=None,
            confidence=0.0,
            valid_tdoa_pairs=len(valid_pairs),
            total_tdoa_pairs=total_pairs,
            rms_residual_s=round(rms_residual_s, 8),
            diagnostics=diagnostics,
        )

    if rms_residual_s > max_rms_residual_s:
        diagnostics.append(
            f"TDOA geometric residual too high: {rms_residual_s:.6f} s > {max_rms_residual_s:.6f} s "
            f"(~{rms_residual_s * wave_velocity_mps:.2f} m inconsistency)."
        )
        return LocalizationResult(
            success=False,
            estimated_position_m=None,
            confidence=0.0,
            valid_tdoa_pairs=len(valid_pairs),
            total_tdoa_pairs=total_pairs,
            rms_residual_s=round(rms_residual_s, 8),
            diagnostics=diagnostics,
        )

    mean_quality = float(np.mean([pair.correlation_quality for pair in valid_pairs]))
    pair_coverage = len(valid_pairs) / max(1, total_pairs)
    residual_factor = math.exp(-rms_residual_s / 0.0005)
    confidence = max(0.0, min(1.0, mean_quality * (0.5 + 0.5 * pair_coverage) * residual_factor))

    diagnostics.append(
        f"Converged using {len(valid_pairs)}/{total_pairs} valid TDOA pairs "
        f"(RMS residual {rms_residual_s * 1000.0:.3f} ms)."
    )

    return LocalizationResult(
        success=True,
        estimated_position_m=Coordinates3D(
            x=round(float(est_xyz[0]), 4),
            y=round(float(est_xyz[1]), 4),
            z=round(float(est_xyz[2]), 4),
        ),
        confidence=round(confidence, 4),
        valid_tdoa_pairs=len(valid_pairs),
        total_tdoa_pairs=total_pairs,
        rms_residual_s=round(rms_residual_s, 8),
        diagnostics=diagnostics,
    )
