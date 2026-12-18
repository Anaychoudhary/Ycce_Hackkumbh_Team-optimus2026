"""Pydantic structural data models for Phase 5 3D rubble reconstruction.

Coordinate and unit conventions:
- Units: metres (m), kilograms (kg), seconds (s), megapascals (MPa).
- Building coordinate frame: origin (0, 0, 0) is the bottom-south-west corner
  of the building bounding box [0, length] x [0, width] x [0, height], where
  z >= 0 measures elevation above ground floor (z = 0).
- `position_m` on RubbleBlock, Void, and EntryHole denotes the minimum corner
  (x_min, y_min, z_min) of the axis-aligned box, and `dimensions_m` denotes
  (length, width, height) along the (x, y, z) axes.
"""

import math
from typing import Any, Literal
from pydantic import BaseModel, Field, field_validator

DefectType = Literal[
    "CRACK",
    "SPALLING",
    "EXPOSED_REBAR",
    "CORROSION",
    "NONE",
    "UNKNOWN",
]

ElementType = Literal["SLAB", "BEAM", "COLUMN", "BLOCK"]

AccessibilityStatus = Literal[
    "CANDIDATE_OPENING",
    "RESTRICTED_SPACE",
    "INTERNAL_CAVITY",
    "BLOCKED",
    "UNVERIFIED",
]

ScenePreset = Literal["small_room", "medium_building", "complex_multi_slab"]


class Position3D(BaseModel):
    """3D coordinates in metres (must be finite numbers)."""

    x: float = Field(..., description="X coordinate in metres")
    y: float = Field(..., description="Y coordinate in metres")
    z: float = Field(..., description="Z coordinate in metres")

    @field_validator("x", "y", "z")
    @classmethod
    def _must_be_finite(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("Coordinate values must be finite numbers.")
        return float(value)


class Dimensions3D(BaseModel):
    """Positive 3D box extents (length along x, width along y, height along z) in metres."""

    length: float = Field(..., gt=0.0, description="Extent along X axis in metres (> 0)")
    width: float = Field(..., gt=0.0, description="Extent along Y axis in metres (> 0)")
    height: float = Field(..., gt=0.0, description="Extent along Z axis in metres (> 0)")

    @field_validator("length", "width", "height")
    @classmethod
    def _must_be_finite_positive(cls, value: float) -> float:
        if not math.isfinite(value) or value <= 0.0:
            raise ValueError("Dimensions must be finite and strictly positive.")
        return float(value)


class RubbleBlock(BaseModel):
    """A single structural concrete element or rubble block in the scene."""

    block_id: str = Field(..., min_length=1, description="Unique block identifier")
    element_type: ElementType = Field(default="BLOCK", description="Structural element category")
    position_m: Position3D = Field(..., description="Minimum-corner (x, y, z) position in metres")
    dimensions_m: Dimensions3D = Field(..., description="Positive (length, width, height) in metres")
    mass_kg: float = Field(..., gt=0.0, description="Block mass in kilograms (> 0)")
    material: str = Field(default="reinforced_concrete", min_length=1)
    concrete_strength_mpa: float = Field(
        ...,
        gt=0.0,
        description="Estimated compressive strength in MPa (> 0)",
    )
    damage_type: DefectType = Field(default="NONE")
    damage_severity: float = Field(default=0.0, ge=0.0, le=1.0)
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)

    @field_validator("mass_kg", "concrete_strength_mpa")
    @classmethod
    def _check_finite_positive(cls, value: float) -> float:
        if not math.isfinite(value) or value <= 0.0:
            raise ValueError("Mass and concrete strength must be finite and strictly positive.")
        return float(value)


class Void(BaseModel):
    """Detected internal empty space inside the collapsed building volume."""

    void_id: str = Field(..., min_length=1)
    position_m: Position3D
    dimensions_m: Dimensions3D
    volume_m3: float = Field(..., gt=0.0, description="Estimated void volume in cubic metres")
    accessibility_status: AccessibilityStatus = Field(default="INTERNAL_CAVITY")


class EntryHole(BaseModel):
    """Candidate perimeter opening leading toward internal rubble space."""

    hole_id: str = Field(..., min_length=1)
    position_m: Position3D
    dimensions_m: Dimensions3D
    clearance_m: float = Field(..., gt=0.0, description="Minimum opening clearance in metres")
    accessibility_status: AccessibilityStatus = Field(default="UNVERIFIED")


class DefectObservation(BaseModel):
    """Structured defect observation supplied to the defect-assessment engine."""

    block_id: str = Field(..., min_length=1)
    defect_type: DefectType
    severity: float = Field(..., ge=0.0, le=1.0)
    location: Position3D
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    source_tag: str = Field(
        default="manual_observation",
        description="Observation source (future extension point for CODEBRIM imagery)",
    )


class DefectRecord(BaseModel):
    """Recorded defect assessment outcome including estimated strength reduction."""

    defect_id: str = Field(..., min_length=1)
    defect_type: DefectType
    severity: float = Field(..., ge=0.0, le=1.0)
    location: Position3D
    affected_block_id: str = Field(..., min_length=1)
    confidence: float = Field(..., ge=0.0, le=1.0)
    estimated_strength_reduction_ratio: float = Field(..., ge=0.0, le=1.0)
    original_strength_mpa: float = Field(..., gt=0.0)
    resulting_strength_mpa: float = Field(..., gt=0.0)
    source_tag: str = Field(default="manual_observation")


class BuildingScene(BaseModel):
    """Complete 3D virtual collapsed-building scene representation."""

    scene_id: str = Field(..., min_length=1, pattern=r"^[A-Za-z0-9_-]+$")
    scene_name: str = Field(..., min_length=1)
    dimensions_m: Dimensions3D
    blocks: list[RubbleBlock] = Field(default_factory=list)
    voids: list[Void] = Field(default_factory=list)
    entry_holes: list[EntryHole] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
