"""Phase 6 structural stability and simplified load distribution engine.

Implements:
A. Block weight estimation from geometry and configurable assumed density.
B. Contact and support detection with configurable tolerance (distinguishing
   geometric contact from confirmed structural connections).
C. Simplified vertical load transfer across the support graph without
   double-counting, including safe cycle/ambiguity detection.
D. Instability indicators (unsupported blocks, excessive overhang, high load
   concentration, poor support distribution, unstable contact arrangements,
   and existing concrete defects).
E. Risk classification (GREEN, YELLOW, RED) with clear explanations.

IMPORTANT SAFETY LIMITATION:
This is a simplified geometric research prototype, NOT a certified structural
engineering tool. Results do NOT prove real-world structural safety or permit
rescuers to enter a collapsed structure.
"""

from collections import deque
import math
from typing import Literal
import numpy as np
from pydantic import BaseModel, Field

try:
    from .geometry_engine import (
        AABB,
        compute_block_centre_m,
        compute_block_volume_m3,
        get_block_aabb,
    )
    from .structure_models import BuildingScene, DefectType, RubbleBlock
except ImportError:
    from geometry_engine import (
        AABB,
        compute_block_centre_m,
        compute_block_volume_m3,
        get_block_aabb,
    )
    from structure_models import BuildingScene, DefectType, RubbleBlock

RiskLevel = Literal["GREEN", "YELLOW", "RED"]
ContactType = Literal["GROUND", "FACE_CONTACT", "INTERSECTING_JOINT"]

STABILITY_DISCLAIMER = (
    "Simplified geometric stability estimate for hackathon research only. "
    "Does NOT certify structural safety, real collapse resistance, or safe rescuer entry."
)


class StabilityConfig(BaseModel):
    """Configurable parameters and assumptions for stability analysis."""

    assumed_density_kg_m3: float = Field(
        default=2400.0,
        gt=0.0,
        description="Assumed concrete density (kg/m^3) used to estimate block mass",
    )
    gravity_mps2: float = Field(
        default=9.81,
        gt=0.0,
        description="Gravitational acceleration (m/s^2)",
    )
    contact_tolerance_m: float = Field(
        default=0.05,
        ge=0.0,
        description="Maximum vertical/horizontal gap (m) treated as geometric face contact",
    )
    min_contact_overlap_m: float = Field(
        default=0.05,
        ge=0.0,
        description="Minimum XY overlap (m) on both axes for valid bearing contact",
    )
    max_joint_penetration_m: float = Field(
        default=0.45,
        ge=0.0,
        description="Maximum vertical overlap (m) treated as an unverified intersecting joint",
    )
    min_support_area_ratio: float = Field(
        default=0.25,
        gt=0.0,
        le=1.0,
        description="Minimum ratio of contact footprint area to block base area",
    )
    high_load_magnification: float = Field(
        default=4.0,
        gt=1.0,
        description="Total-load to self-weight ratio flagging high load concentration",
    )
    allowable_bearing_fraction: float = Field(
        default=0.35,
        gt=0.0,
        le=1.0,
        description="Assumed fraction of concrete_strength_mpa used for bearing-stress check",
    )


class SupportRelationship(BaseModel):
    """Directed support edge indicating `supporting_block_id` bears `supported_block_id`."""

    supported_block_id: str
    supporting_block_id: str
    contact_type: ContactType
    contact_area_m2: float = Field(..., ge=0.0)
    load_share_fraction: float = Field(..., ge=0.0, le=1.0)
    transferred_load_n: float = Field(..., ge=0.0)
    connection_verified: bool = Field(
        default=False,
        description="Always False for purely geometric contact (not structurally verified)",
    )


class BlockStabilityResult(BaseModel):
    """Per-block weight, support, load transfer, and instability summary."""

    block_id: str
    estimated_volume_m3: float
    estimated_mass_kg: float
    estimated_self_weight_n: float
    estimated_transferred_load_n: float
    estimated_total_load_n: float
    ground_supported: bool
    supporting_block_ids: list[str] = Field(default_factory=list)
    supported_block_ids: list[str] = Field(default_factory=list)
    support_area_ratio: float = Field(..., ge=0.0)
    estimated_bearing_stress_mpa: float | None = None
    damage_type: DefectType
    damage_severity: float
    concrete_strength_mpa: float
    stability_indicators: list[str] = Field(default_factory=list)


class SceneStabilityResult(BaseModel):
    """Scene-level and block-level structural stability analysis output."""

    scene_id: str
    overall_risk: RiskLevel
    risk_explanation: str
    total_blocks: int
    supported_blocks: int
    unsupported_blocks: int
    estimated_total_mass_kg: float
    estimated_total_load_n: float
    block_results: list[BlockStabilityResult]
    support_relationships: list[SupportRelationship]
    instability_indicators: list[str]
    warnings: list[str]
    assumptions: list[str]
    disclaimer: str = STABILITY_DISCLAIMER


def _xy_overlap_box(
    box_a: AABB,
    box_b: AABB,
) -> tuple[float, float, float, float, float, float] | None:
    """Return (min_x, max_x, min_y, max_y, dx, dy) of XY intersection if positive."""
    ix0 = max(box_a.min_x, box_b.min_x)
    ix1 = min(box_a.max_x, box_b.max_x)
    iy0 = max(box_a.min_y, box_b.min_y)
    iy1 = min(box_a.max_y, box_b.max_y)
    dx = ix1 - ix0
    dy = iy1 - iy0
    if dx <= 0.0 or dy <= 0.0:
        return None
    return (ix0, ix1, iy0, iy1, dx, dy)


def _detect_vertical_contact(
    upper: RubbleBlock,
    lower: RubbleBlock,
    upper_box: AABB,
    lower_box: AABB,
    cfg: StabilityConfig,
) -> tuple[ContactType, tuple[float, float, float, float, float]] | None:
    """Determine if `lower` geometrically supports `upper` from underneath.

    Returns (contact_type, (ix0, ix1, iy0, iy1, area_m2)) or None.
    """
    xy = _xy_overlap_box(upper_box, lower_box)
    if xy is None:
        return None
    ix0, ix1, iy0, iy1, dx, dy = xy
    if dx < cfg.min_contact_overlap_m or dy < cfg.min_contact_overlap_m:
        return None

    # `lower` must sit meaningfully below `upper` so side-by-side blocks never
    # treat each other as vertical supports.
    if upper_box.min_z <= lower_box.min_z + 1e-4 or upper_box.max_z <= lower_box.max_z + 1e-4:
        return None

    vertical_gap = upper_box.min_z - lower_box.max_z
    area = float(dx * dy)

    if -cfg.contact_tolerance_m <= vertical_gap <= cfg.contact_tolerance_m:
        return "FACE_CONTACT", (ix0, ix1, iy0, iy1, area)

    penetration = -vertical_gap
    if cfg.contact_tolerance_m < penetration <= cfg.max_joint_penetration_m:
        return "INTERSECTING_JOINT", (ix0, ix1, iy0, iy1, area)

    return None


def distribute_loads_over_support_graph(
    self_weights_n: dict[str, float],
    support_weights: dict[str, dict[str, float]],
) -> tuple[dict[str, float], dict[str, dict[str, float]], list[str]]:
    """Propagate vertical loads from top blocks down to supports without double-counting.

    Args:
        self_weights_n: Mapping block_id -> estimated self-weight in Newtons.
        support_weights: Mapping supported_block_id -> {supporting_block_id: contact_area_m2}.

    Returns:
        (transferred_load_n, edge_transferred_loads_n, cycle_block_ids)
    """
    all_ids = list(self_weights_n.keys())
    transferred_n: dict[str, float] = {bid: 0.0 for bid in all_ids}
    edge_loads: dict[str, dict[str, float]] = {bid: {} for bid in all_ids}

    # Directed edge upper -> lower means upper transfers load onto lower.
    in_degree: dict[str, int] = {bid: 0 for bid in all_ids}
    clean_supports: dict[str, dict[str, float]] = {}

    for upper_id, supports in support_weights.items():
        valid_supports: dict[str, float] = {}
        for lower_id, area in supports.items():
            if lower_id in self_weights_n and lower_id != upper_id:
                valid_supports[lower_id] = max(0.0, float(area))
                in_degree[lower_id] += 1
        clean_supports[upper_id] = valid_supports

    # Kahn's topological sort starts from top blocks (in_degree == 0)
    queue: deque[str] = deque(bid for bid in all_ids if in_degree[bid] == 0)
    processed: set[str] = set()

    while queue:
        uid = queue.popleft()
        processed.add(uid)
        total_u = self_weights_n[uid] + transferred_n[uid]

        supports = clean_supports.get(uid, {})
        if supports:
            total_area = sum(supports.values())
            for sid, area in supports.items():
                share = (area / total_area) if total_area > 0.0 else (1.0 / len(supports))
                chunk = total_u * share
                transferred_n[sid] += chunk
                edge_loads[uid][sid] = chunk

                in_degree[sid] -= 1
                if in_degree[sid] == 0:
                    queue.append(sid)

    # Any remaining unprocessed nodes belong to or sit downstream of a cycle
    cycle_blocks = [bid for bid in all_ids if bid not in processed]
    return transferred_n, edge_loads, cycle_blocks


def analyze_scene_stability(
    scene: BuildingScene,
    config: StabilityConfig | None = None,
) -> SceneStabilityResult:
    """Run simplified block weight, support contact, load transfer, and risk analysis."""
    cfg = config or StabilityConfig()

    assumptions = [
        f"Assumed concrete density: {cfg.assumed_density_kg_m3:.1f} kg/m^3.",
        f"Assumed gravitational acceleration: {cfg.gravity_mps2:.2f} m/s^2.",
        f"Geometric face-contact tolerance: {cfg.contact_tolerance_m:.3f} m; min XY overlap: {cfg.min_contact_overlap_m:.3f} m.",
        f"Intersecting-joint vertical penetration threshold: {cfg.max_joint_penetration_m:.3f} m (treated as unverified geometric contact).",
        "Load distribution models vertical gravity transfer only (ignores bending moments, shear, friction, and dynamic impact).",
        "Geometric contact does NOT confirm an intact structural connection.",
    ]
    warnings: list[str] = []

    if not scene.blocks:
        warnings.append("Scene contains no blocks to analyze.")
        return SceneStabilityResult(
            scene_id=scene.scene_id,
            overall_risk="YELLOW",
            risk_explanation="Scene has zero rubble blocks; stability cannot be assessed meaningfully.",
            total_blocks=0,
            supported_blocks=0,
            unsupported_blocks=0,
            estimated_total_mass_kg=0.0,
            estimated_total_load_n=0.0,
            block_results=[],
            support_relationships=[],
            instability_indicators=["EMPTY_SCENE"],
            warnings=warnings,
            assumptions=assumptions,
        )

    aabbs = {b.block_id: get_block_aabb(b) for b in scene.blocks}
    volumes_m3 = {b.block_id: compute_block_volume_m3(b) for b in scene.blocks}
    masses_kg = {
        b.block_id: volumes_m3[b.block_id] * cfg.assumed_density_kg_m3
        for b in scene.blocks
    }
    self_weights_n = {
        bid: masses_kg[bid] * cfg.gravity_mps2 for bid in masses_kg
    }

    # Build support map
    ground_supported: dict[str, bool] = {}
    support_areas: dict[str, dict[str, float]] = {b.block_id: {} for b in scene.blocks}
    support_contact_types: dict[str, dict[str, ContactType]] = {b.block_id: {} for b in scene.blocks}
    support_patches: dict[str, list[tuple[float, float, float, float]]] = {
        b.block_id: [] for b in scene.blocks
    }
    supported_children: dict[str, list[str]] = {b.block_id: [] for b in scene.blocks}

    for upper in scene.blocks:
        u_box = aabbs[upper.block_id]
        on_ground = -cfg.contact_tolerance_m <= u_box.min_z <= cfg.contact_tolerance_m
        ground_supported[upper.block_id] = on_ground

        if on_ground:
            support_patches[upper.block_id].append(
                (u_box.min_x, u_box.max_x, u_box.min_y, u_box.max_y)
            )

        for lower in scene.blocks:
            if upper.block_id == lower.block_id:
                continue
            contact = _detect_vertical_contact(
                upper=upper,
                lower=lower,
                upper_box=u_box,
                lower_box=aabbs[lower.block_id],
                cfg=cfg,
            )
            if contact is None:
                continue
            ctype, (ix0, ix1, iy0, iy1, area) = contact
            support_areas[upper.block_id][lower.block_id] = area
            support_contact_types[upper.block_id][lower.block_id] = ctype
            support_patches[upper.block_id].append((ix0, ix1, iy0, iy1))
            supported_children[lower.block_id].append(upper.block_id)

    # Ambiguous coplanar vertical overlap check (blocks occupying nearly same Z band with XY overlap)
    ambiguous_blocks: set[str] = set()
    for i in range(len(scene.blocks)):
        for j in range(i + 1, len(scene.blocks)):
            b1, b2 = scene.blocks[i], scene.blocks[j]
            box1, box2 = aabbs[b1.block_id], aabbs[b2.block_id]
            xy = _xy_overlap_box(box1, box2)
            if xy is None:
                continue
            _, _, _, _, dx, dy = xy
            if dx < cfg.min_contact_overlap_m or dy < cfg.min_contact_overlap_m:
                continue
            oz = min(box1.max_z, box2.max_z) - max(box1.min_z, box2.min_z)
            if oz > cfg.max_joint_penetration_m:
                ambiguous_blocks.add(b1.block_id)
                ambiguous_blocks.add(b2.block_id)

    # If a block rests directly on ground z=0, its weight transfers directly to ground
    # rather than sideways into neighboring ground blocks.
    load_graph_inputs = {
        bid: ({} if ground_supported[bid] else support_areas[bid])
        for bid in support_areas
    }
    transferred_n, edge_loads, cycle_blocks = distribute_loads_over_support_graph(
        self_weights_n=self_weights_n,
        support_weights=load_graph_inputs,
    )

    if cycle_blocks:
        warnings.append(
            f"Cyclic support dependency detected involving blocks: {', '.join(cycle_blocks)}."
        )
    if ambiguous_blocks:
        warnings.append(
            f"Significant 3D geometric overlap (> {cfg.max_joint_penetration_m:.2f} m) on blocks: "
            f"{', '.join(sorted(ambiguous_blocks))}."
        )

    # Build SupportRelationship records
    relationships: list[SupportRelationship] = []
    for upper in scene.blocks:
        uid = upper.block_id
        s_map = support_areas[uid]
        if not s_map:
            continue
        total_area = sum(s_map.values())
        for sid, area in s_map.items():
            share = (area / total_area) if total_area > 0.0 else (1.0 / len(s_map))
            t_load = edge_loads.get(uid, {}).get(sid, 0.0)
            relationships.append(
                SupportRelationship(
                    supported_block_id=uid,
                    supporting_block_id=sid,
                    contact_type=support_contact_types[uid][sid],
                    contact_area_m2=round(area, 4),
                    load_share_fraction=round(share, 4),
                    transferred_load_n=round(t_load, 2),
                    connection_verified=False,
                )
            )

    # Evaluate per-block indicators
    block_results: list[BlockStabilityResult] = []
    scene_indicators: set[str] = set()
    supported_count = 0
    unsupported_count = 0
    has_red_trigger = False
    has_yellow_trigger = False

    for block in scene.blocks:
        bid = block.block_id
        u_box = aabbs[bid]
        base_area = block.dimensions_m.length * block.dimensions_m.width
        is_ground = ground_supported[bid]
        sup_ids = sorted(support_areas[bid].keys())
        has_support = is_ground or len(sup_ids) > 0

        if has_support:
            supported_count += 1
        else:
            unsupported_count += 1

        self_w = self_weights_n[bid]
        trans_w = transferred_n[bid]
        total_w = self_w + trans_w

        if is_ground:
            support_area_m2 = base_area
            area_ratio = 1.0
        else:
            support_area_m2 = sum(support_areas[bid].values())
            area_ratio = min(1.0, support_area_m2 / max(base_area, 1e-9))

        bearing_stress_mpa: float | None = None
        if support_area_m2 > 1e-6:
            bearing_stress_mpa = round((total_w / support_area_m2) / 1e6, 5)

        indicators: list[str] = []

        if not has_support:
            indicators.append("UNSUPPORTED_BLOCK")
            has_red_trigger = True

        # Overhang check for blocks supported by other blocks
        if not is_ground and sup_ids:
            patches = support_patches[bid]
            sup_min_x = min(p[0] for p in patches)
            sup_max_x = max(p[1] for p in patches)
            sup_min_y = min(p[2] for p in patches)
            sup_max_y = max(p[3] for p in patches)
            centre = compute_block_centre_m(block)

            centre_outside = (
                centre.x < sup_min_x - 1e-6
                or centre.x > sup_max_x + 1e-6
                or centre.y < sup_min_y - 1e-6
                or centre.y > sup_max_y + 1e-6
            )
            if centre_outside:
                indicators.append("EXCESSIVE_OVERHANG")
                has_red_trigger = True

            if area_ratio < cfg.min_support_area_ratio or (
                len(sup_ids) == 1 and max(block.dimensions_m.length, block.dimensions_m.width) >= 2.5 and area_ratio < 0.45
            ):
                indicators.append("POOR_SUPPORT_DISTRIBUTION")
                has_yellow_trigger = True

        # High load concentration check
        allowable_mpa = cfg.allowable_bearing_fraction * block.concrete_strength_mpa
        load_ratio = total_w / max(self_w, 1e-6)
        if bearing_stress_mpa is not None and bearing_stress_mpa > allowable_mpa:
            indicators.append("HIGH_LOAD_CONCENTRATION")
            has_red_trigger = True
        elif load_ratio >= cfg.high_load_magnification:
            indicators.append("HIGH_LOAD_CONCENTRATION")
            has_yellow_trigger = True

        # Unstable/unverified intersecting joint check
        if sup_ids and all(
            support_contact_types[bid][sid] == "INTERSECTING_JOINT" for sid in sup_ids
        ):
            indicators.append("UNSTABLE_CONTACT_ARRANGEMENT")
            has_yellow_trigger = True

        if bid in cycle_blocks:
            indicators.append("CYCLIC_SUPPORT_DEPENDENCY")
            has_red_trigger = True

        if bid in ambiguous_blocks:
            indicators.append("AMBIGUOUS_OVERLAPPING_GEOMETRY")
            has_yellow_trigger = True

        # Existing concrete defect check (from Phase 5 defect_analysis)
        if block.damage_type != "NONE":
            if block.damage_severity >= 0.7 or block.concrete_strength_mpa < 12.0:
                indicators.append("SEVERE_CONCRETE_DEFECT")
                if supported_children[bid] or total_w > self_w * 1.5:
                    has_red_trigger = True
                else:
                    has_yellow_trigger = True
            elif block.damage_severity >= 0.35 or block.concrete_strength_mpa < 20.0:
                indicators.append("EXISTING_DEFECT_CONCERN")
                has_yellow_trigger = True

        for ind in indicators:
            scene_indicators.add(ind)

        block_results.append(
            BlockStabilityResult(
                block_id=bid,
                estimated_volume_m3=round(volumes_m3[bid], 4),
                estimated_mass_kg=round(masses_kg[bid], 2),
                estimated_self_weight_n=round(self_w, 2),
                estimated_transferred_load_n=round(trans_w, 2),
                estimated_total_load_n=round(total_w, 2),
                ground_supported=is_ground,
                supporting_block_ids=sup_ids,
                supported_block_ids=sorted(supported_children[bid]),
                support_area_ratio=round(area_ratio, 4),
                estimated_bearing_stress_mpa=bearing_stress_mpa,
                damage_type=block.damage_type,
                damage_severity=block.damage_severity,
                concrete_strength_mpa=block.concrete_strength_mpa,
                stability_indicators=indicators,
            )
        )

    if has_red_trigger:
        overall_risk: RiskLevel = "RED"
        explanation = (
            "RED risk: critical geometric instability indicators detected "
            f"({', '.join(sorted(scene_indicators))})."
        )
    elif has_yellow_trigger:
        overall_risk = "YELLOW"
        explanation = (
            "YELLOW risk: moderate geometric or defect concerns detected "
            f"({', '.join(sorted(scene_indicators))})."
        )
    else:
        overall_risk = "GREEN"
        explanation = (
            "GREEN risk: all blocks appear geometrically supported within simplified "
            "model assumptions; physical connections remain unverified."
        )

    total_mass = sum(masses_kg.values())
    total_self_load = sum(self_weights_n.values())

    return SceneStabilityResult(
        scene_id=scene.scene_id,
        overall_risk=overall_risk,
        risk_explanation=explanation,
        total_blocks=len(scene.blocks),
        supported_blocks=supported_count,
        unsupported_blocks=unsupported_count,
        estimated_total_mass_kg=round(total_mass, 2),
        estimated_total_load_n=round(total_self_load, 2),
        block_results=block_results,
        support_relationships=relationships,
        instability_indicators=sorted(scene_indicators),
        warnings=warnings,
        assumptions=assumptions,
    )
