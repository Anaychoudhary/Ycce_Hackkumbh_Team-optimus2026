"""Pydantic request and response models for the SUB-SURFACE backend API.

These models define the JSON shapes accepted and returned by each endpoint.
All response values generated right now are temporary mock data for frontend
and API integration — they do not represent real sensor detection or
structural safety calculations.
"""

from typing import Literal, Union
from pydantic import BaseModel, Field

try:
    from .detection_models import (
        DetectionClassification,
        DetectionFeatures,
        SensorFeatureSummary,
    )
    from .stability_analysis import SceneStabilityResult, StabilityConfig
    from .structure_models import (
        BuildingScene,
        DefectObservation,
        DefectRecord,
        EntryHole,
        RubbleBlock,
        ScenePreset,
        Void,
    )
except ImportError:
    from detection_models import (
        DetectionClassification,
        DetectionFeatures,
        SensorFeatureSummary,
    )
    from stability_analysis import SceneStabilityResult, StabilityConfig
    from structure_models import (
        BuildingScene,
        DefectObservation,
        DefectRecord,
        EntryHole,
        RubbleBlock,
        ScenePreset,
        Void,
    )

Number = Union[int, float]


class Point3D(BaseModel):
    """A 3D coordinate in meters."""

    x: Number = Field(..., description="X coordinate in meters")
    y: Number = Field(..., description="Y coordinate in meters")
    z: Number = Field(..., description="Z coordinate in meters")


# ---------------------------------------------------------------------------
# GET /api/health
# ---------------------------------------------------------------------------


class HealthResponse(BaseModel):
    """Health check response confirming the backend is running."""

    status: str
    project: str
    version: str


# ---------------------------------------------------------------------------
# POST /api/analyze
# ---------------------------------------------------------------------------


class AnalyzeRequest(BaseModel):
    """Optional input payload for survivor/subsurface signal analysis."""

    sensor_id: str = Field(default="SENS-01", min_length=1, description="Identifier of the sensor unit")
    signal_strength: float = Field(
        default=0.85,
        ge=0.0,
        le=1.0,
        description="Normalized signal strength between 0.0 and 1.0",
    )
    notes: str | None = Field(default=None, description="Optional field notes")


class AnalyzeResponse(BaseModel):
    """Mock response for subsurface survivor detection analysis."""

    detected: bool
    position_m: Point3D
    confidence: float = Field(..., ge=0.0, le=1.0)
    status: str


# ---------------------------------------------------------------------------
# POST /api/simulate-removal
# ---------------------------------------------------------------------------


class SimulateRemovalRequest(BaseModel):
    """Optional input payload specifying which debris block to simulate removing."""

    block_id: str = Field(default="B03", min_length=1, description="Target debris block ID")


class SimulateRemovalResponse(BaseModel):
    """Mock response for debris block removal stability simulation."""

    block_id: str
    max_displacement_m: float
    threshold_m: float
    unstable: bool


# ---------------------------------------------------------------------------
# POST /api/shoring
# ---------------------------------------------------------------------------


class ShoringRequest(BaseModel):
    """Optional input payload for shoring support check."""

    block_id: str = Field(default="B03", min_length=1, description="Target block ID to support")
    prop_capacity_kn: float = Field(default=50.0, gt=0.0, description="Support prop capacity in kN")
    prop_count: int = Field(default=2, ge=1, description="Number of shoring props")


class ShoringResponse(BaseModel):
    """Mock response for shoring safety factor check."""

    factor_of_safety: float
    target_factor_of_safety: float
    passes: bool


# ---------------------------------------------------------------------------
# POST /api/route
# ---------------------------------------------------------------------------


class RouteRequest(BaseModel):
    """Optional start and goal coordinates for rescue path planning."""

    start: Point3D = Field(default_factory=lambda: Point3D(x=0, y=0, z=0))
    goal: Point3D = Field(default_factory=lambda: Point3D(x=5, y=4, z=0))


class RouteResponse(BaseModel):
    """Mock response for rescue route calculation."""

    found: bool
    distance_m: float
    risk: Literal["GREEN", "AMBER", "RED"]
    path: list[Point3D]


# ---------------------------------------------------------------------------
# POST /api/localize (Phase 3)
# ---------------------------------------------------------------------------


class LocalizeRequest(BaseModel):
    """Validated input payload for running Phase 3 TDOA + 3D localization."""

    scenario_id: str | None = Field(
        default="scenario_a",
        min_length=1,
        max_length=64,
        pattern=r"^[A-Za-z0-9_-]+$",
        description="Safe scenario folder name under backend/generated_signals/",
    )
    scenario_dir: str | None = Field(
        default=None,
        min_length=1,
        description="Optional explicit scenario directory path (no '..' traversal allowed)",
    )
    apply_bandpass: bool = Field(
        default=True,
        description="Whether to apply zero-phase SciPy Butterworth band-pass filtering",
    )
    bandpass_low_hz: float = Field(default=70.0, gt=0.0, description="Low cutoff in Hz")
    bandpass_high_hz: float = Field(default=220.0, gt=0.0, description="High cutoff in Hz")


class TDOAPairSummary(BaseModel):
    """Pairwise TDOA diagnostic summary returned by /api/localize."""

    sensor_a: str
    sensor_b: str
    tdoa_s: float
    correlation_quality: float
    is_valid: bool
    reason: str


class LocalizeResponse(BaseModel):
    """Result and diagnostics of Phase 3 3D TDOA localization."""

    scenario_name: str
    success: bool
    estimated_position_m: Point3D | None = None
    confidence: float = Field(..., ge=0.0, le=1.0)
    valid_tdoa_pairs: int
    total_tdoa_pairs: int
    rms_residual_s: float | None = None
    diagnostics: list[str]
    tdoa_estimates: list[TDOAPairSummary]


# ---------------------------------------------------------------------------
# POST /api/decoy-test (Phase 4)
# ---------------------------------------------------------------------------


class DecoyTestRequest(LocalizeRequest):
    """Validated input payload for Phase 4 multi-sensor detection and decoy rejection."""


class DecoyTestResponse(BaseModel):
    """Classification, confidence/evidence score, and diagnostic features for a scenario."""

    scenario_name: str
    classification: DetectionClassification
    confidence: float = Field(..., ge=0.0, le=1.0)
    evidence_score: float = Field(..., ge=0.0, le=1.0)
    estimated_position_m: Point3D | None = None
    features: DetectionFeatures
    sensor_features: list[SensorFeatureSummary]
    tdoa_estimates: list[TDOAPairSummary]
    reasons: list[str]
    warnings: list[str]


# ---------------------------------------------------------------------------
# Phase 5: 3D Rubble Reconstruction & Geometry Endpoints
# ---------------------------------------------------------------------------


class StructureGenerateRequest(BaseModel):
    """Validated request payload for generating a synthetic 3D rubble scene."""

    preset: ScenePreset = Field(default="small_room", description="Scene size/complexity preset")
    seed: int = Field(default=42, description="Deterministic random seed")
    scene_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=64,
        pattern=r"^[A-Za-z0-9_-]+$",
        description="Optional custom scene identifier",
    )
    scene_name: str | None = Field(default=None, min_length=1, description="Optional scene title")
    voxel_size_m: float = Field(
        default=0.25,
        gt=0.05,
        le=1.0,
        description="Spatial voxel resolution in metres for internal void analysis",
    )


class StructureVoidsResponse(BaseModel):
    """Internal void and candidate entry-hole summary for a stored BuildingScene."""

    scene_id: str
    scene_name: str
    void_count: int
    entry_hole_count: int
    total_void_volume_m3: float
    voids: list[Void]
    entry_holes: list[EntryHole]
    disclaimer: str


class ApplyDefectsRequest(BaseModel):
    """Validated batch of concrete defect observations to apply to a scene."""

    observations: list[DefectObservation] = Field(..., min_length=1)


class ApplyDefectsResponse(BaseModel):
    """Summary of applied defects and updated concrete block strengths."""

    scene_id: str
    applied_defects: list[DefectRecord]
    updated_blocks: list[RubbleBlock]
    disclaimer: str


# ---------------------------------------------------------------------------
# Phase 6: Structural Stability & Load Analysis Endpoint
# ---------------------------------------------------------------------------


class StabilityAnalysisRequest(StabilityConfig):
    """Optional overrides for Phase 6 structural stability assumptions."""


class StabilityAnalysisResponse(SceneStabilityResult):
    """Scene-level and block-level structural stability analysis response."""


# ---------------------------------------------------------------------------
# Standard error format
# ---------------------------------------------------------------------------


class ErrorResponse(BaseModel):
    """Standard JSON error payload returned on handled errors."""

    error: str
    detail: str | list | dict | None = None
