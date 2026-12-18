"""Phase 5 3D geometry engine for virtual collapsed-building reconstruction.

Provides:
1. Axis-aligned bounding box (AABB) calculations.
2. Block volume calculations.
3. Block centre calculations.
4. Centre-to-centre and surface-to-surface distances between blocks.
5. Bounding-box overlap detection.
6. Scene boundary validation.
7. Voxel-based internal void identification (strictly inside building bounds).
8. Voxel-based void volume estimation.
9. Candidate entry-hole detection along building perimeter faces.
10. Basic clearance checking (note: never certifies human entry safety).
"""

import math
import numpy as np
from pydantic import BaseModel, Field
from scipy import ndimage

try:
    from .structure_models import (
        AccessibilityStatus,
        BuildingScene,
        Dimensions3D,
        EntryHole,
        Position3D,
        RubbleBlock,
        Void,
    )
except ImportError:
    from structure_models import (
        AccessibilityStatus,
        BuildingScene,
        Dimensions3D,
        EntryHole,
        Position3D,
        RubbleBlock,
        Void,
    )


class AABB(BaseModel):
    """Axis-aligned bounding box in metres."""

    min_x: float
    min_y: float
    min_z: float
    max_x: float
    max_y: float
    max_z: float


class BlockOverlapPair(BaseModel):
    """Two overlapping rubble blocks and their intersection volume."""

    block_a: str
    block_b: str
    overlap_volume_m3: float


class BoundaryValidationResult(BaseModel):
    """Result of checking whether all blocks lie inside the building volume."""

    is_valid: bool
    out_of_bounds_block_ids: list[str] = Field(default_factory=list)
    violations: list[str] = Field(default_factory=list)


class ClearanceCheckResult(BaseModel):
    """Result of basic geometric clearance checking (not a human-safety certification)."""

    clearance_m: float
    required_clearance_m: float
    passes_clearance: bool
    accessibility_status: AccessibilityStatus
    note: str


class SceneGeometryAnalysis(BaseModel):
    """Full geometric analysis summary for a BuildingScene."""

    boundary_validation: BoundaryValidationResult
    total_block_volume_m3: float
    occupied_voxel_volume_m3: float
    internal_void_volume_m3: float
    overlapping_pairs: list[BlockOverlapPair]
    voids: list[Void]
    entry_holes: list[EntryHole]


def get_block_aabb(block: RubbleBlock) -> AABB:
    """Return the axis-aligned bounding box of a RubbleBlock."""
    p = block.position_m
    d = block.dimensions_m
    return AABB(
        min_x=p.x,
        min_y=p.y,
        min_z=p.z,
        max_x=p.x + d.length,
        max_y=p.y + d.width,
        max_z=p.z + d.height,
    )


def compute_block_volume_m3(block: RubbleBlock) -> float:
    """Compute a block's volume in cubic metres."""
    d = block.dimensions_m
    return float(d.length * d.width * d.height)


def compute_block_centre_m(block: RubbleBlock) -> Position3D:
    """Compute the 3D centre point of a RubbleBlock in metres."""
    p = block.position_m
    d = block.dimensions_m
    return Position3D(
        x=round(p.x + 0.5 * d.length, 6),
        y=round(p.y + 0.5 * d.width, 6),
        z=round(p.z + 0.5 * d.height, 6),
    )


def compute_centre_distance_m(block_a: RubbleBlock, block_b: RubbleBlock) -> float:
    """Return Euclidean distance in metres between the centres of two blocks."""
    ca = compute_block_centre_m(block_a)
    cb = compute_block_centre_m(block_b)
    return math.sqrt((ca.x - cb.x) ** 2 + (ca.y - cb.y) ** 2 + (ca.z - cb.z) ** 2)


def compute_block_surface_distance_m(block_a: RubbleBlock, block_b: RubbleBlock) -> float:
    """Return shortest distance in metres between two block AABBs (0.0 if touching/overlapping)."""
    a = get_block_aabb(block_a)
    b = get_block_aabb(block_b)
    dx = max(0.0, a.min_x - b.max_x, b.min_x - a.max_x)
    dy = max(0.0, a.min_y - b.max_y, b.min_y - a.max_y)
    dz = max(0.0, a.min_z - b.max_z, b.min_z - a.max_z)
    return math.sqrt(dx * dx + dy * dy + dz * dz)


def compute_aabb_overlap_volume(
    box_a: AABB,
    box_b: AABB,
    tolerance_m: float = 1e-9,
) -> float:
    """Return intersection volume in cubic metres (0.0 if boxes do not overlap)."""
    ox = min(box_a.max_x, box_b.max_x) - max(box_a.min_x, box_b.min_x)
    oy = min(box_a.max_y, box_b.max_y) - max(box_a.min_y, box_b.min_y)
    oz = min(box_a.max_z, box_b.max_z) - max(box_a.min_z, box_b.min_z)
    if ox <= tolerance_m or oy <= tolerance_m or oz <= tolerance_m:
        return 0.0
    return float(ox * oy * oz)


def check_blocks_overlap(
    block_a: RubbleBlock,
    block_b: RubbleBlock,
    tolerance_m: float = 1e-9,
) -> bool:
    """Return True when two blocks have positive 3D AABB intersection volume."""
    return (
        compute_aabb_overlap_volume(
            get_block_aabb(block_a),
            get_block_aabb(block_b),
            tolerance_m=tolerance_m,
        )
        > 0.0
    )


def find_overlapping_block_pairs(
    blocks: list[RubbleBlock],
    tolerance_m: float = 1e-9,
) -> list[BlockOverlapPair]:
    """Find all pairs of blocks whose AABBs overlap."""
    overlaps: list[BlockOverlapPair] = []
    aabbs = [get_block_aabb(b) for b in blocks]
    for i in range(len(blocks)):
        for j in range(i + 1, len(blocks)):
            vol = compute_aabb_overlap_volume(aabbs[i], aabbs[j], tolerance_m=tolerance_m)
            if vol > 0.0:
                overlaps.append(
                    BlockOverlapPair(
                        block_a=blocks[i].block_id,
                        block_b=blocks[j].block_id,
                        overlap_volume_m3=round(vol, 6),
                    )
                )
    return overlaps


def validate_scene_boundaries(
    scene: BuildingScene,
    tolerance_m: float = 1e-6,
) -> BoundaryValidationResult:
    """Verify every block lies within [0, length] x [0, width] x [0, height]."""
    b_dims = scene.dimensions_m
    bad_ids: list[str] = []
    violations: list[str] = []

    for block in scene.blocks:
        box = get_block_aabb(block)
        block_issues: list[str] = []
        if box.min_x < -tolerance_m or box.max_x > b_dims.length + tolerance_m:
            block_issues.append(f"x=[{box.min_x:.3f}, {box.max_x:.3f}] outside [0, {b_dims.length:.3f}]")
        if box.min_y < -tolerance_m or box.max_y > b_dims.width + tolerance_m:
            block_issues.append(f"y=[{box.min_y:.3f}, {box.max_y:.3f}] outside [0, {b_dims.width:.3f}]")
        if box.min_z < -tolerance_m or box.max_z > b_dims.height + tolerance_m:
            block_issues.append(f"z=[{box.min_z:.3f}, {box.max_z:.3f}] outside [0, {b_dims.height:.3f}]")

        if block_issues:
            bad_ids.append(block.block_id)
            violations.append(f"{block.block_id}: {'; '.join(block_issues)}")

    return BoundaryValidationResult(
        is_valid=len(bad_ids) == 0,
        out_of_bounds_block_ids=bad_ids,
        violations=violations,
    )


def check_clearance(
    dimensions_m: Dimensions3D,
    required_clearance_m: float = 0.50,
) -> ClearanceCheckResult:
    """Evaluate minimum opening clearance against a target dimension.

    NOTE: Basic geometric clearance checking is NOT a structural-safety
    certification and does NOT guarantee safe human entry.
    """
    if required_clearance_m <= 0.0:
        raise ValueError("required_clearance_m must be positive.")

    clearance = min(dimensions_m.length, dimensions_m.width, dimensions_m.height)
    # For a wall opening, clearance is the smaller of its two cross-sectional spans;
    # for a 3D box whose depth equals one voxel/wall slice, take the larger two or
    # let caller pass the 2D opening dimensions cleanly. Here we compute min of
    # the two largest axes when one axis is a thin slice, or min of all 3 if > 0.
    sorted_dims = sorted([dimensions_m.length, dimensions_m.width, dimensions_m.height])
    opening_clearance = sorted_dims[1] if sorted_dims[0] < 0.35 and sorted_dims[1] >= 0.35 else clearance

    passes = opening_clearance >= required_clearance_m
    status: AccessibilityStatus = "CANDIDATE_OPENING" if passes else "RESTRICTED_SPACE"
    note = (
        f"Geometric clearance {opening_clearance:.2f} m meets {required_clearance_m:.2f} m check (unverified structurally)."
        if passes
        else f"Geometric clearance {opening_clearance:.2f} m is below {required_clearance_m:.2f} m threshold."
    )
    return ClearanceCheckResult(
        clearance_m=round(opening_clearance, 4),
        required_clearance_m=required_clearance_m,
        passes_clearance=passes,
        accessibility_status=status,
        note=note,
    )


def _build_occupancy_grid(
    scene: BuildingScene,
    voxel_size_m: float,
) -> tuple[np.ndarray, tuple[float, float, float]]:
    """Discretize the building interior into occupied vs. empty voxels.

    Strictly clips blocks to [0, L] x [0, W] x [0, H] so space outside the
    building boundary is never represented in the occupancy grid.
    """
    if voxel_size_m <= 0.0:
        raise ValueError("voxel_size_m must be positive.")

    nx = max(1, int(math.ceil(scene.dimensions_m.length / voxel_size_m)))
    ny = max(1, int(math.ceil(scene.dimensions_m.width / voxel_size_m)))
    nz = max(1, int(math.ceil(scene.dimensions_m.height / voxel_size_m)))

    occupied = np.zeros((nx, ny, nz), dtype=bool)
    dx = scene.dimensions_m.length / nx
    dy = scene.dimensions_m.width / ny
    dz = scene.dimensions_m.height / nz

    for block in scene.blocks:
        box = get_block_aabb(block)
        # Intersect block AABB with the building boundary [0, L] x [0, W] x [0, H]
        x0 = max(0.0, box.min_x)
        x1 = min(scene.dimensions_m.length, box.max_x)
        y0 = max(0.0, box.min_y)
        y1 = min(scene.dimensions_m.width, box.max_y)
        z0 = max(0.0, box.min_z)
        z1 = min(scene.dimensions_m.height, box.max_z)

        if x1 <= x0 or y1 <= y0 or z1 <= z0:
            # Block is completely outside the building boundary
            continue

        ix0 = max(0, min(nx - 1, int(math.floor(x0 / dx + 1e-9))))
        ix1 = max(ix0 + 1, min(nx, int(math.ceil(x1 / dx - 1e-9))))
        iy0 = max(0, min(ny - 1, int(math.floor(y0 / dy + 1e-9))))
        iy1 = max(iy0 + 1, min(ny, int(math.ceil(y1 / dy - 1e-9))))
        iz0 = max(0, min(nz - 1, int(math.floor(z0 / dz + 1e-9))))
        iz1 = max(iz0 + 1, min(nz, int(math.ceil(z1 / dz - 1e-9))))

        occupied[ix0:ix1, iy0:iy1, iz0:iz1] = True

    return occupied, (dx, dy, dz)


def detect_internal_voids_and_entry_holes(
    scene: BuildingScene,
    voxel_size_m: float = 0.25,
    min_void_volume_m3: float = 0.30,
    min_entry_clearance_m: float = 0.50,
) -> tuple[list[Void], list[EntryHole], np.ndarray, tuple[float, float, float]]:
    """Identify internal voids and candidate entry openings strictly inside the building.

    Method:
    1. Build a 3D boolean voxel grid covering strictly [0, L] x [0, W] x [0, H].
       Exterior space outside the building is never added to the grid.
    2. An empty voxel (`~occupied`) is classified as *sheltered internal empty space*
       if either:
       (a) there is at least one occupied voxel above it in the same (x, y) column
           (meaning it sits beneath collapsed slabs/beams/rubble), OR
       (b) it belongs to a 3D connected empty pocket that does not touch the open
           top boundary `z = height` (enclosed interior cavity).
    3. Connected 6-neighbor components above `min_void_volume_m3` become `Void` objects.
    4. Perimeter faces of the building where sheltered internal voids meet the
       exterior boundary with contiguous opening dimensions >= `min_entry_clearance_m`
       are recorded as candidate `EntryHole` objects.
    """
    occupied, (dx, dy, dz) = _build_occupancy_grid(scene, voxel_size_m=voxel_size_m)
    nx, ny, nz = occupied.shape
    voxel_vol = dx * dy * dz

    empty = ~occupied

    # Compute cumulative rubble overhead: has_overhead[x, y, z] is True if any z' > z is occupied
    has_overhead = np.zeros_like(occupied, dtype=bool)
    if nz > 1:
        cum_above = np.cumsum(occupied[:, :, ::-1], axis=2)[:, :, ::-1]
        has_overhead[:, :, :-1] = cum_above[:, :, 1:] > 0

    # Any empty voxel connected to the top sky boundary without overhead is open sky air
    # unless sheltered by overhead rubble. Label 3D empty pockets that are sheltered:
    # A pocket is internal if it is either sheltered from above OR enclosed (not touching top sky).
    # First mark voxels that have an unobstructed vertical path to sky (z = nz-1).
    open_sky_column = empty & (~has_overhead)
    # Mark enclosed empty pockets not connected to open_sky_column at z=nz-1
    labels_all_empty, n_all = ndimage.label(empty)
    sky_labels = set(np.unique(labels_all_empty[:, :, -1][open_sky_column[:, :, -1]]))
    sky_labels.discard(0)

    enclosed_or_sheltered = (empty & has_overhead) | (
        empty & (~np.isin(labels_all_empty, list(sky_labels)))
    )

    # Require at least one block in the building so a completely empty building isn't a rubble void
    if not np.any(occupied):
        return [], [], occupied, (dx, dy, dz)

    void_labels, num_voids = ndimage.label(enclosed_or_sheltered)
    voids: list[Void] = []
    entry_holes: list[EntryHole] = []

    perimeter_touches: list[tuple[str, slice, int, np.ndarray]] = []

    void_counter = 1
    hole_counter = 1

    for label_id in range(1, num_voids + 1):
        mask = void_labels == label_id
        voxel_count = int(np.sum(mask))
        volume_m3 = voxel_count * voxel_vol
        if volume_m3 < min_void_volume_m3:
            continue

        xs, ys, zs = np.where(mask)
        min_x = float(xs.min()) * dx
        max_x = float(xs.max() + 1) * dx
        min_y = float(ys.min()) * dy
        max_y = float(ys.max() + 1) * dy
        min_z = float(zs.min()) * dz
        max_z = float(zs.max() + 1) * dz

        void_dims = Dimensions3D(
            length=round(max_x - min_x, 4),
            width=round(max_y - min_y, 4),
            height=round(max_z - min_z, 4),
        )

        # Check perimeter faces where this internal void opens to the building boundary
        touches_perimeter = False
        face_specs = [
            ("x_min", 0.0, mask[0, :, :], dy, dz, "x"),
            ("x_max", scene.dimensions_m.length - dx, mask[-1, :, :], dy, dz, "x"),
            ("y_min", 0.0, mask[:, 0, :], dx, dz, "y"),
            ("y_max", scene.dimensions_m.width - dy, mask[:, -1, :], dx, dz, "y"),
        ]

        for face_name, fixed_coord, face_mask_2d, u_step, v_step, axis in face_specs:
            if not np.any(face_mask_2d):
                continue
            touches_perimeter = True
            comp_2d, n_2d = ndimage.label(face_mask_2d)
            for c_id in range(1, n_2d + 1):
                c_mask = comp_2d == c_id
                us, vs = np.where(c_mask)
                span_u = float(us.max() - us.min() + 1) * u_step
                span_v = float(vs.max() - vs.min() + 1) * v_step
                clearance = min(span_u, span_v)
                if clearance < 0.30:
                    continue

                u_min_m = float(us.min()) * u_step
                v_min_m = float(vs.min()) * v_step

                if axis == "x":
                    h_pos = Position3D(x=round(fixed_coord, 4), y=round(u_min_m, 4), z=round(v_min_m, 4))
                    h_dims = Dimensions3D(
                        length=round(dx, 4),
                        width=round(span_u, 4),
                        height=round(span_v, 4),
                    )
                else:
                    h_pos = Position3D(x=round(u_min_m, 4), y=round(fixed_coord, 4), z=round(v_min_m, 4))
                    h_dims = Dimensions3D(
                        length=round(span_u, 4),
                        width=round(dy, 4),
                        height=round(span_v, 4),
                    )

                clr_check = check_clearance(h_dims, required_clearance_m=min_entry_clearance_m)
                entry_holes.append(
                    EntryHole(
                        hole_id=f"H{hole_counter:02d}",
                        position_m=h_pos,
                        dimensions_m=h_dims,
                        clearance_m=clr_check.clearance_m,
                        accessibility_status=clr_check.accessibility_status,
                    )
                )
                hole_counter += 1

        void_status: AccessibilityStatus = (
            "CANDIDATE_OPENING" if touches_perimeter and min(void_dims.length, void_dims.width, void_dims.height) >= min_entry_clearance_m
            else "INTERNAL_CAVITY"
        )
        voids.append(
            Void(
                void_id=f"V{void_counter:02d}",
                position_m=Position3D(x=round(min_x, 4), y=round(min_y, 4), z=round(min_z, 4)),
                dimensions_m=void_dims,
                volume_m3=round(volume_m3, 4),
                accessibility_status=void_status,
            )
        )
        void_counter += 1

    return voids, entry_holes, occupied, (dx, dy, dz)


def analyze_scene_geometry(
    scene: BuildingScene,
    voxel_size_m: float = 0.25,
    min_void_volume_m3: float = 0.30,
    min_entry_clearance_m: float = 0.50,
) -> SceneGeometryAnalysis:
    """Run boundary checks, block volume/overlap stats, void detection, and entry-hole checks."""
    boundary_res = validate_scene_boundaries(scene)
    total_block_vol = sum(compute_block_volume_m3(b) for b in scene.blocks)
    overlaps = find_overlapping_block_pairs(scene.blocks)
    voids, holes, occupied, (dx, dy, dz) = detect_internal_voids_and_entry_holes(
        scene,
        voxel_size_m=voxel_size_m,
        min_void_volume_m3=min_void_volume_m3,
        min_entry_clearance_m=min_entry_clearance_m,
    )
    voxel_vol = dx * dy * dz
    occupied_vol = float(np.sum(occupied)) * voxel_vol
    void_vol = sum(v.volume_m3 for v in voids)

    return SceneGeometryAnalysis(
        boundary_validation=boundary_res,
        total_block_volume_m3=round(total_block_vol, 4),
        occupied_voxel_volume_m3=round(occupied_vol, 4),
        internal_void_volume_m3=round(void_vol, 4),
        overlapping_pairs=overlaps,
        voids=voids,
        entry_holes=holes,
    )
