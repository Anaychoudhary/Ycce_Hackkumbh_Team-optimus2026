"""Phase 5 deterministic synthetic 3D rubble scene generator.

Supports three building presets:
1. `small_room`: Small collapsed room (6m x 5m x 3.5m)
2. `medium_building`: Medium collapsed building (10m x 8m x 5.5m)
3. `complex_multi_slab`: Complex multi-slab rubble scene (14m x 12m x 7.5m)

Each preset contains concrete slabs, beams, columns, irregularly positioned
blocks, plausible partial overlaps at crushed joints, sheltered internal voids,
and candidate perimeter entry openings.

IMPORTANT ASSUMPTION:
These synthetic block assemblies are simplified geometric test scenes for
algorithm prototyping and Phase 6 mechanics preparation. They do NOT reproduce
real structural collapse physics.
"""

import numpy as np

try:
    from .geometry_engine import analyze_scene_geometry, compute_block_volume_m3
    from .structure_models import (
        BuildingScene,
        Dimensions3D,
        ElementType,
        Position3D,
        RubbleBlock,
        ScenePreset,
    )
except ImportError:
    from geometry_engine import analyze_scene_geometry, compute_block_volume_m3
    from structure_models import (
        BuildingScene,
        Dimensions3D,
        ElementType,
        Position3D,
        RubbleBlock,
        ScenePreset,
    )

CONCRETE_DENSITY_KG_M3 = 2400.0

SYNTHETIC_SCENE_ASSUMPTIONS = (
    "Simplified axis-aligned concrete block assembly (slabs, beams, columns, "
    "and rubble blocks) placed deterministically inside building bounds. "
    "Does NOT reproduce real structural collapse physics."
)


def _make_block(
    block_id: str,
    element_type: ElementType,
    x: float,
    y: float,
    z: float,
    length: float,
    width: float,
    height: float,
    building_dims: Dimensions3D,
    rng: np.random.Generator,
    base_strength_mpa: float = 28.0,
) -> RubbleBlock:
    """Create a validated RubbleBlock clipped cleanly inside building_dims."""
    # Clamp dimensions and position so generated presets always pass boundary checks.
    clamped_l = min(max(0.25, length), building_dims.length)
    clamped_w = min(max(0.25, width), building_dims.width)
    clamped_h = min(max(0.20, height), building_dims.height)

    clamped_x = float(np.clip(x, 0.0, max(0.0, building_dims.length - clamped_l)))
    clamped_y = float(np.clip(y, 0.0, max(0.0, building_dims.width - clamped_w)))
    clamped_z = float(np.clip(z, 0.0, max(0.0, building_dims.height - clamped_h)))

    dims = Dimensions3D(
        length=round(clamped_l, 4),
        width=round(clamped_w, 4),
        height=round(clamped_h, 4),
    )
    pos = Position3D(
        x=round(clamped_x, 4),
        y=round(clamped_y, 4),
        z=round(clamped_z, 4),
    )

    volume = dims.length * dims.width * dims.height
    density_jitter = float(rng.uniform(0.95, 1.05))
    mass_kg = round(volume * CONCRETE_DENSITY_KG_M3 * density_jitter, 2)
    strength_mpa = round(float(base_strength_mpa * rng.uniform(0.88, 1.12)), 2)

    return RubbleBlock(
        block_id=block_id,
        element_type=element_type,
        position_m=pos,
        dimensions_m=dims,
        mass_kg=mass_kg,
        material="reinforced_concrete",
        concrete_strength_mpa=strength_mpa,
        damage_type="NONE",
        damage_severity=0.0,
        confidence=1.0,
    )


def _generate_small_room_blocks(
    building_dims: Dimensions3D,
    rng: np.random.Generator,
) -> list[RubbleBlock]:
    """Generate slabs, columns, beams, and rubble blocks for a small collapsed room."""
    blocks: list[RubbleBlock] = []
    idx = 1

    def next_id() -> str:
        nonlocal idx
        bid = f"B{idx:02d}"
        idx += 1
        return bid

    # Collapsed perimeter wall/column segments leaving a clear side opening at y in [1.2, 3.0] on x=0
    blocks.append(_make_block(next_id(), "COLUMN", 0.0, 0.0, 0.0, 0.45, 0.45, 1.85, building_dims, rng, 30.0))
    blocks.append(_make_block(next_id(), "COLUMN", 0.0, 4.4, 0.0, 0.45, 0.60, 1.90, building_dims, rng, 30.0))
    blocks.append(_make_block(next_id(), "COLUMN", 5.4, 0.0, 0.0, 0.60, 0.50, 1.75, building_dims, rng, 29.0))
    blocks.append(_make_block(next_id(), "COLUMN", 5.4, 4.4, 0.0, 0.60, 0.60, 1.80, building_dims, rng, 29.0))

    # Fallen beams spanning / partially intersecting column tops
    blocks.append(_make_block(next_id(), "BEAM", 0.2, 0.1, 1.55, 5.5, 0.40, 0.35, building_dims, rng, 28.0))
    blocks.append(_make_block(next_id(), "BEAM", 0.2, 4.3, 1.60, 5.4, 0.45, 0.35, building_dims, rng, 28.0))

    # Large spanning collapsed roof slab sheltering an internal void (z = 0..1.70 beneath it)
    blocks.append(_make_block(next_id(), "SLAB", 0.0, 0.3, 1.75, 5.8, 4.4, 0.32, building_dims, rng, 27.0))

    # Back wall debris pile (x >= 3.8) leaving front/center void open toward x=0
    for _ in range(4):
        bx = float(rng.uniform(3.6, 5.0))
        by = float(rng.uniform(0.4, 3.8))
        bz = float(rng.uniform(0.0, 0.9))
        bl = float(rng.uniform(0.7, 1.1))
        bw = float(rng.uniform(0.6, 1.0))
        bh = float(rng.uniform(0.4, 0.7))
        blocks.append(_make_block(next_id(), "BLOCK", bx, by, bz, bl, bw, bh, building_dims, rng, 25.0))

    # Two roof rubble chunks resting on top of the collapsed roof slab
    for _ in range(2):
        bx = float(rng.uniform(1.0, 4.2))
        by = float(rng.uniform(1.0, 3.4))
        blocks.append(_make_block(next_id(), "BLOCK", bx, by, 2.02, 0.9, 0.8, 0.45, building_dims, rng, 24.0))

    return blocks


def _generate_medium_building_blocks(
    building_dims: Dimensions3D,
    rng: np.random.Generator,
) -> list[RubbleBlock]:
    """Generate a two-level medium collapsed building with multiple slabs and voids."""
    blocks: list[RubbleBlock] = []
    idx = 1

    def next_id() -> str:
        nonlocal idx
        bid = f"B{idx:02d}"
        idx += 1
        return bid

    # Ground-level columns (with a collapsed gap on the west wall x=0)
    col_xy = [(0.0, 0.0), (0.0, 7.3), (4.8, 0.0), (4.8, 7.3), (9.3, 0.0), (9.3, 7.3)]
    for cx, cy in col_xy:
        h = float(rng.uniform(1.8, 2.1))
        blocks.append(_make_block(next_id(), "COLUMN", cx, cy, 0.0, 0.6, 0.6, h, building_dims, rng, 31.0))

    # Beams supporting level-1 pancake slab
    blocks.append(_make_block(next_id(), "BEAM", 0.3, 0.2, 1.75, 9.4, 0.45, 0.40, building_dims, rng, 29.0))
    blocks.append(_make_block(next_id(), "BEAM", 0.3, 7.2, 1.80, 9.4, 0.45, 0.40, building_dims, rng, 29.0))
    blocks.append(_make_block(next_id(), "BEAM", 4.6, 0.4, 1.70, 0.50, 7.0, 0.40, building_dims, rng, 28.0))

    # Level-1 slab broken into two overlapping slabs creating sheltered cavities below
    blocks.append(_make_block(next_id(), "SLAB", 0.0, 0.4, 1.95, 5.4, 7.0, 0.35, building_dims, rng, 27.0))
    blocks.append(_make_block(next_id(), "SLAB", 5.0, 0.6, 1.65, 5.0, 6.8, 0.35, building_dims, rng, 26.0))

    # Upper level tilted/collapsed roof slab leaving a second-tier cavity
    blocks.append(_make_block(next_id(), "COLUMN", 1.2, 1.2, 2.25, 0.5, 0.5, 1.5, building_dims, rng, 28.0))
    blocks.append(_make_block(next_id(), "COLUMN", 7.8, 6.2, 1.95, 0.5, 0.5, 1.6, building_dims, rng, 28.0))
    blocks.append(_make_block(next_id(), "SLAB", 1.0, 1.0, 3.55, 7.6, 5.8, 0.32, building_dims, rng, 26.0))

    # Irregular rubble blocks inside lower and upper bays (leaving front-left cavity open)
    for _ in range(7):
        bx = float(rng.uniform(5.2, 8.6))
        by = float(rng.uniform(1.0, 6.2))
        bz = float(rng.uniform(0.0, 0.9))
        blocks.append(
            _make_block(
                next_id(),
                "BLOCK",
                bx,
                by,
                bz,
                float(rng.uniform(0.8, 1.4)),
                float(rng.uniform(0.7, 1.3)),
                float(rng.uniform(0.45, 0.85)),
                building_dims,
                rng,
                24.0,
            )
        )
    for _ in range(4):
        bx = float(rng.uniform(2.0, 7.0))
        by = float(rng.uniform(2.0, 5.0))
        blocks.append(
            _make_block(
                next_id(),
                "BLOCK",
                bx,
                by,
                float(rng.uniform(2.25, 2.9)),
                float(rng.uniform(0.8, 1.3)),
                float(rng.uniform(0.8, 1.2)),
                float(rng.uniform(0.4, 0.7)),
                building_dims,
                rng,
                23.0,
            )
        )

    return blocks


def _generate_complex_multi_slab_blocks(
    building_dims: Dimensions3D,
    rng: np.random.Generator,
) -> list[RubbleBlock]:
    """Generate a complex multi-slab rubble scene with layered slabs, beams, and cavities."""
    blocks: list[RubbleBlock] = []
    idx = 1

    def next_id() -> str:
        nonlocal idx
        bid = f"B{idx:02d}"
        idx += 1
        return bid

    # Perimeter and interior crushed columns
    for cx in (0.0, 6.8, 13.3):
        for cy in (0.0, 5.8, 11.3):
            h = float(rng.uniform(1.7, 2.3))
            blocks.append(_make_block(next_id(), "COLUMN", cx, cy, 0.0, 0.65, 0.65, h, building_dims, rng, 32.0))

    # Intersecting primary beams
    for by in (0.3, 5.7, 11.1):
        blocks.append(_make_block(next_id(), "BEAM", 0.3, by, 1.85, 13.3, 0.50, 0.42, building_dims, rng, 30.0))
    for bx in (0.3, 6.7):
        blocks.append(_make_block(next_id(), "BEAM", bx, 0.4, 1.90, 0.50, 11.0, 0.40, building_dims, rng, 29.0))

    # Lower fractured floor slabs (4 quadrants with slight overlaps and gaps)
    blocks.append(_make_block(next_id(), "SLAB", 0.0, 0.5, 2.15, 7.2, 5.6, 0.34, building_dims, rng, 27.0))
    blocks.append(_make_block(next_id(), "SLAB", 6.8, 0.4, 1.95, 7.2, 5.8, 0.34, building_dims, rng, 27.0))
    blocks.append(_make_block(next_id(), "SLAB", 0.2, 6.0, 2.05, 6.9, 5.7, 0.34, building_dims, rng, 26.0))
    blocks.append(_make_block(next_id(), "SLAB", 6.6, 5.9, 2.25, 7.4, 5.9, 0.34, building_dims, rng, 26.0))

    # Mid-level collapsed columns & upper multi-slab deck
    for cx, cy in ((1.5, 1.5), (11.5, 1.5), (1.5, 10.0), (11.5, 10.0), (6.5, 6.0)):
        blocks.append(_make_block(next_id(), "COLUMN", cx, cy, 2.35, 0.55, 0.55, float(rng.uniform(1.6, 2.1)), building_dims, rng, 29.0))

    blocks.append(_make_block(next_id(), "SLAB", 1.2, 1.2, 4.10, 6.2, 9.6, 0.36, building_dims, rng, 26.0))
    blocks.append(_make_block(next_id(), "SLAB", 6.9, 1.4, 3.85, 5.6, 9.2, 0.36, building_dims, rng, 25.0))

    # Dense irregular concrete rubble blocks distributed across lower and upper tiers
    for _ in range(14):
        bx = float(rng.uniform(3.5, 12.2))
        by = float(rng.uniform(1.0, 10.5))
        bz = float(rng.uniform(0.0, 1.2))
        blocks.append(
            _make_block(
                next_id(),
                "BLOCK",
                bx,
                by,
                bz,
                float(rng.uniform(0.8, 1.6)),
                float(rng.uniform(0.8, 1.5)),
                float(rng.uniform(0.45, 0.95)),
                building_dims,
                rng,
                24.0,
            )
        )
    for _ in range(8):
        bx = float(rng.uniform(2.0, 11.0))
        by = float(rng.uniform(2.0, 9.5))
        blocks.append(
            _make_block(
                next_id(),
                "BLOCK",
                bx,
                by,
                float(rng.uniform(2.45, 3.3)),
                float(rng.uniform(0.9, 1.5)),
                float(rng.uniform(0.8, 1.4)),
                float(rng.uniform(0.4, 0.8)),
                building_dims,
                rng,
                23.0,
            )
        )

    return blocks


def generate_rubble_scene(
    preset: ScenePreset = "small_room",
    seed: int = 42,
    scene_id: str | None = None,
    scene_name: str | None = None,
    voxel_size_m: float = 0.25,
) -> BuildingScene:
    """Deterministically generate and geometrically analyze a synthetic BuildingScene."""
    if voxel_size_m <= 0.0:
        raise ValueError("voxel_size_m must be positive.")

    rng = np.random.default_rng(seed)

    if preset == "small_room":
        building_dims = Dimensions3D(length=6.0, width=5.0, height=3.5)
        blocks = _generate_small_room_blocks(building_dims, rng)
        default_name = "Small Collapsed Room"
    elif preset == "medium_building":
        building_dims = Dimensions3D(length=10.0, width=8.0, height=5.5)
        blocks = _generate_medium_building_blocks(building_dims, rng)
        default_name = "Medium Collapsed Building"
    elif preset == "complex_multi_slab":
        building_dims = Dimensions3D(length=14.0, width=12.0, height=7.5)
        blocks = _generate_complex_multi_slab_blocks(building_dims, rng)
        default_name = "Complex Multi-Slab Rubble Scene"
    else:
        raise ValueError(f"Unsupported scene preset: {preset}")

    resolved_id = scene_id or f"{preset}_{seed}"
    resolved_name = scene_name or default_name

    draft_scene = BuildingScene(
        scene_id=resolved_id,
        scene_name=resolved_name,
        dimensions_m=building_dims,
        blocks=blocks,
        voids=[],
        entry_holes=[],
        metadata={},
    )

    analysis = analyze_scene_geometry(draft_scene, voxel_size_m=voxel_size_m)
    element_counts = {
        etype: sum(1 for b in blocks if b.element_type == etype)
        for etype in ("SLAB", "BEAM", "COLUMN", "BLOCK")
    }

    return BuildingScene(
        scene_id=resolved_id,
        scene_name=resolved_name,
        dimensions_m=building_dims,
        blocks=blocks,
        voids=analysis.voids,
        entry_holes=analysis.entry_holes,
        metadata={
            "preset": preset,
            "seed": seed,
            "voxel_size_m": voxel_size_m,
            "block_count": len(blocks),
            "element_counts": element_counts,
            "total_block_volume_m3": round(sum(compute_block_volume_m3(b) for b in blocks), 4),
            "occupied_voxel_volume_m3": analysis.occupied_voxel_volume_m3,
            "internal_void_volume_m3": analysis.internal_void_volume_m3,
            "overlapping_pair_count": len(analysis.overlapping_pairs),
            "boundary_valid": analysis.boundary_validation.is_valid,
            "defects": [],
            "assumptions": SYNTHETIC_SCENE_ASSUMPTIONS,
        },
    )
