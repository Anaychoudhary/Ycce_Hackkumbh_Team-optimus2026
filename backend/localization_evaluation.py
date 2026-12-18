"""Phase 3 post-localization evaluation module for SUB-SURFACE.

IMPORTANT:
This is the ONLY Phase 3 module permitted to load `ground_truth.json`.
Ground-truth coordinates are read strictly AFTER localization has completed
to measure synthetic accuracy and must NEVER be passed into localization.
"""

import json
import math
from pathlib import Path
from pydantic import BaseModel, Field

try:
    from .localization import LocalizationResult
    from .signal_models import Coordinates3D, GroundTruthEvaluation
except ImportError:
    from localization import LocalizationResult
    from signal_models import Coordinates3D, GroundTruthEvaluation


class LocalizationEvaluationResult(BaseModel):
    """Comparison of estimated 3D source coordinates against ground truth."""

    scenario_name: str
    source_present: bool
    localization_succeeded: bool
    estimated_position_m: Coordinates3D | None = None
    true_position_m: Coordinates3D | None = None
    euclidean_error_m: float | None = Field(
        default=None,
        description="3D Euclidean distance between estimated and true coordinates in metres",
    )
    axis_errors_m: dict[str, float] | None = None
    error_threshold_m: float
    within_threshold: bool
    notes: str


def load_ground_truth(scenario_dir: Path | str) -> GroundTruthEvaluation:
    """Load `ground_truth.json` from a scenario directory for evaluation only."""
    gt_path = Path(scenario_dir) / "ground_truth.json"
    if not gt_path.is_file():
        raise FileNotFoundError(f"Missing ground_truth.json in {scenario_dir}")
    raw = json.loads(gt_path.read_text(encoding="utf-8"))
    return GroundTruthEvaluation.model_validate(raw)


def evaluate_localization(
    localization_result: LocalizationResult,
    ground_truth_source: Path | str | GroundTruthEvaluation,
    error_threshold_m: float = 0.5,
) -> LocalizationEvaluationResult:
    """Evaluate a completed LocalizationResult against ground truth."""
    if error_threshold_m <= 0.0:
        raise ValueError("error_threshold_m must be positive.")

    gt = (
        ground_truth_source
        if isinstance(ground_truth_source, GroundTruthEvaluation)
        else load_ground_truth(ground_truth_source)
    )

    # Case 1: Empty rubble (no buried source)
    if not gt.source_present or gt.ground_truth_source_coordinates_m is None:
        correctly_rejected = not localization_result.success
        note = (
            "Correctly rejected: no buried source present in scenario."
            if correctly_rejected
            else "False positive: localization reported a source when none was present."
        )
        return LocalizationEvaluationResult(
            scenario_name=gt.scenario_name,
            source_present=False,
            localization_succeeded=localization_result.success,
            estimated_position_m=localization_result.estimated_position_m,
            true_position_m=None,
            euclidean_error_m=None,
            axis_errors_m=None,
            error_threshold_m=error_threshold_m,
            within_threshold=correctly_rejected,
            notes=note,
        )

    true_pos = gt.ground_truth_source_coordinates_m

    # Case 2: Source exists, but localization failed
    if not localization_result.success or localization_result.estimated_position_m is None:
        return LocalizationEvaluationResult(
            scenario_name=gt.scenario_name,
            source_present=True,
            localization_succeeded=False,
            estimated_position_m=None,
            true_position_m=true_pos,
            euclidean_error_m=None,
            axis_errors_m=None,
            error_threshold_m=error_threshold_m,
            within_threshold=False,
            notes="Source was present, but localization did not succeed.",
        )

    # Case 3: Both estimated and true coordinates exist -> calculate Euclidean error
    est_pos = localization_result.estimated_position_m
    dx = est_pos.x - true_pos.x
    dy = est_pos.y - true_pos.y
    dz = est_pos.z - true_pos.z
    error_m = math.sqrt(dx * dx + dy * dy + dz * dz)
    within = error_m <= error_threshold_m

    return LocalizationEvaluationResult(
        scenario_name=gt.scenario_name,
        source_present=True,
        localization_succeeded=True,
        estimated_position_m=est_pos,
        true_position_m=true_pos,
        euclidean_error_m=round(error_m, 4),
        axis_errors_m={
            "dx": round(dx, 4),
            "dy": round(dy, 4),
            "dz": round(dz, 4),
        },
        error_threshold_m=error_threshold_m,
        within_threshold=within,
        notes=(
            f"Euclidean error {error_m:.4f} m is within {error_threshold_m:.2f} m threshold."
            if within
            else f"Euclidean error {error_m:.4f} m exceeds {error_threshold_m:.2f} m threshold."
        ),
    )
