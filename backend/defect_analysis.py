"""Phase 5 preliminary concrete defect-assessment engine for SUB-SURFACE.

Supported defect types:
- CRACK
- SPALLING
- EXPOSED_REBAR
- CORROSION
- NONE
- UNKNOWN

IMPORTANT DISCLAIMER:
Strength-reduction factors below are configurable simulation assumptions for
hackathon prototyping and Phase 6 mechanics preparation. They are NOT certified
structural-engineering capacity formulas. Image-based defect recognition is NOT
performed here without an actual trained vision model and image input; a future
extension hook (`assess_defects_from_codebrim_predictions`) is provided for
CODEBRIM-derived predictions.
"""

from typing import Sequence

try:
    from .structure_models import (
        BuildingScene,
        DefectObservation,
        DefectRecord,
        DefectType,
        Position3D,
    )
except ImportError:
    from structure_models import (
        BuildingScene,
        DefectObservation,
        DefectRecord,
        DefectType,
        Position3D,
    )

# Configurable simulation strength-reduction multiplier at severity = 1.0.
DEFAULT_STRENGTH_REDUCTION_FACTORS: dict[DefectType, float] = {
    "NONE": 0.00,
    "CRACK": 0.25,
    "SPALLING": 0.35,
    "CORROSION": 0.40,
    "EXPOSED_REBAR": 0.50,
    "UNKNOWN": 0.15,
}

MIN_RESIDUAL_STRENGTH_MPA = 1.0
MAX_SINGLE_REDUCTION_RATIO = 0.85

DEFECT_ASSUMPTION_DISCLAIMER = (
    "Strength-reduction values are configurable simulation assumptions, not "
    "certified structural-engineering assessments."
)


def compute_strength_reduction_ratio(
    defect_type: DefectType,
    severity: float,
    reduction_factors: dict[DefectType, float] | None = None,
) -> float:
    """Compute fractional compressive-strength reduction in [0.0, 0.85]."""
    if not (0.0 <= severity <= 1.0):
        raise ValueError("Defect severity must be between 0.0 and 1.0.")

    factors = reduction_factors or DEFAULT_STRENGTH_REDUCTION_FACTORS
    base_factor = factors.get(defect_type, factors["UNKNOWN"])
    raw_ratio = base_factor * severity
    return round(min(MAX_SINGLE_REDUCTION_RATIO, max(0.0, raw_ratio)), 4)


def apply_defect_observations(
    scene: BuildingScene,
    observations: Sequence[DefectObservation],
    reduction_factors: dict[DefectType, float] | None = None,
) -> tuple[BuildingScene, list[DefectRecord]]:
    """Apply structured defect observations to blocks in a BuildingScene.

    Updates each affected block's `concrete_strength_mpa`, `damage_type`,
    `damage_severity`, and `confidence`, and appends structured `DefectRecord`
    entries into `scene.metadata["defects"]`.
    """
    if not observations:
        raise ValueError("At least one defect observation must be provided.")

    updated_scene = scene.model_copy(deep=True)
    block_lookup = {block.block_id: block for block in updated_scene.blocks}

    existing_defects = list(updated_scene.metadata.get("defects", []))
    defect_counter = len(existing_defects) + 1
    applied_records: list[DefectRecord] = []

    for obs in observations:
        if obs.block_id not in block_lookup:
            raise KeyError(
                f"Block '{obs.block_id}' does not exist in scene '{scene.scene_id}'."
            )

        block = block_lookup[obs.block_id]
        original_strength = block.concrete_strength_mpa
        reduction_ratio = compute_strength_reduction_ratio(
            defect_type=obs.defect_type,
            severity=obs.severity,
            reduction_factors=reduction_factors,
        )
        resulting_strength = max(
            MIN_RESIDUAL_STRENGTH_MPA,
            round(original_strength * (1.0 - reduction_ratio), 3),
        )

        block.concrete_strength_mpa = resulting_strength
        if obs.defect_type != "NONE" or block.damage_type == "NONE":
            block.damage_type = obs.defect_type
            block.damage_severity = round(max(block.damage_severity, obs.severity), 4)
        block.confidence = round(obs.confidence, 4)

        record = DefectRecord(
            defect_id=f"D{defect_counter:03d}",
            defect_type=obs.defect_type,
            severity=round(obs.severity, 4),
            location=obs.location,
            affected_block_id=obs.block_id,
            confidence=round(obs.confidence, 4),
            estimated_strength_reduction_ratio=reduction_ratio,
            original_strength_mpa=original_strength,
            resulting_strength_mpa=resulting_strength,
            source_tag=obs.source_tag,
        )
        defect_counter += 1
        applied_records.append(record)
        existing_defects.append(record.model_dump())

    updated_scene.metadata["defects"] = existing_defects
    updated_scene.metadata["defect_disclaimer"] = DEFECT_ASSUMPTION_DISCLAIMER
    return updated_scene, applied_records


def assess_defects_from_codebrim_predictions(
    scene: BuildingScene,
    codebrim_predictions: Sequence[dict],
) -> tuple[BuildingScene, list[DefectRecord]]:
    """Future extension point for CODEBRIM multi-label concrete defect predictions.

    NOTE: This function expects pre-computed structured prediction records from
    an external trained vision pipeline (fields: `block_id`, `defect_type`,
    `severity`, `confidence`, `location`). It does NOT perform image recognition
    on raw pixels.
    """
    observations: list[DefectObservation] = []
    for pred in codebrim_predictions:
        loc_raw = pred.get("location", {"x": 0.0, "y": 0.0, "z": 0.0})
        observations.append(
            DefectObservation(
                block_id=str(pred["block_id"]),
                defect_type=pred.get("defect_type", "UNKNOWN"),
                severity=float(pred.get("severity", 0.5)),
                confidence=float(pred.get("confidence", 0.5)),
                location=Position3D.model_validate(loc_raw),
                source_tag="codebrim_prediction",
            )
        )
    return apply_defect_observations(scene, observations)
