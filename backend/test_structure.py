"""Automated tests for Phase 5 3D rubble reconstruction, geometry, defects, and API."""

import math
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

try:
    from .defect_analysis import (
        apply_defect_observations,
        assess_defects_from_codebrim_predictions,
        compute_strength_reduction_ratio,
    )
    from .geometry_engine import (
        analyze_scene_geometry,
        check_blocks_overlap,
        check_clearance,
        compute_block_centre_m,
        compute_block_surface_distance_m,
        compute_block_volume_m3,
        compute_centre_distance_m,
        find_overlapping_block_pairs,
        get_block_aabb,
        validate_scene_boundaries,
    )
    from .main import app
    from .rubble_scene import generate_rubble_scene
    from .structure_models import (
        BuildingScene,
        DefectObservation,
        Dimensions3D,
        Position3D,
        RubbleBlock,
    )
    from .structure_store import (
        LocalStructureStore,
        SceneNotFoundError,
        default_structure_store,
    )
except ImportError:
    from defect_analysis import (
        apply_defect_observations,
        assess_defects_from_codebrim_predictions,
        compute_strength_reduction_ratio,
    )
    from geometry_engine import (
        analyze_scene_geometry,
        check_blocks_overlap,
        check_clearance,
        compute_block_centre_m,
        compute_block_surface_distance_m,
        compute_block_volume_m3,
        compute_centre_distance_m,
        find_overlapping_block_pairs,
        get_block_aabb,
        validate_scene_boundaries,
    )
    from main import app
    from rubble_scene import generate_rubble_scene
    from structure_models import (
        BuildingScene,
        DefectObservation,
        Dimensions3D,
        Position3D,
        RubbleBlock,
    )
    from structure_store import (
        LocalStructureStore,
        SceneNotFoundError,
        default_structure_store,
    )

client = TestClient(app)


def test_presets_and_determinism() -> None:
    """Verify small, medium, and complex scenes generate deterministically."""
    small_1 = generate_rubble_scene(preset="small_room", seed=42)
    small_2 = generate_rubble_scene(preset="small_room", seed=42)
    small_diff = generate_rubble_scene(preset="small_room", seed=99)
    medium = generate_rubble_scene(preset="medium_building", seed=42)
    complex_scene = generate_rubble_scene(preset="complex_multi_slab", seed=42)

    assert small_1.model_dump() == small_2.model_dump()
    assert small_1.blocks != small_diff.blocks

    for scene in (small_1, medium, complex_scene):
        types = {b.element_type for b in scene.blocks}
        assert {"SLAB", "BEAM", "COLUMN", "BLOCK"}.issubset(types)
        assert validate_scene_boundaries(scene).is_valid is True
        assert len(scene.voids) >= 1
        assert len(scene.entry_holes) >= 1

    assert len(small_1.blocks) < len(medium.blocks) < len(complex_scene.blocks)


def test_block_validation_rejects_invalid_dimensions_and_coordinates() -> None:
    """Verify negative/zero dimensions, non-positive mass/strength, and NaN fail validation."""
    with pytest.raises(ValidationError):
        Dimensions3D(length=-1.0, width=2.0, height=1.0)

    with pytest.raises(ValidationError):
        Dimensions3D(length=1.0, width=0.0, height=1.0)

    with pytest.raises(ValidationError):
        Position3D(x=float("nan"), y=0.0, z=0.0)

    with pytest.raises(ValidationError):
        RubbleBlock(
            block_id="BAD1",
            position_m=Position3D(x=0.0, y=0.0, z=0.0),
            dimensions_m=Dimensions3D(length=1.0, width=1.0, height=1.0),
            mass_kg=-50.0,
            concrete_strength_mpa=25.0,
        )

    with pytest.raises(ValidationError):
        RubbleBlock(
            block_id="BAD2",
            position_m=Position3D(x=0.0, y=0.0, z=0.0),
            dimensions_m=Dimensions3D(length=1.0, width=1.0, height=1.0),
            mass_kg=100.0,
            concrete_strength_mpa=0.0,
        )


def test_geometry_volume_centre_distance_overlap_and_boundaries() -> None:
    """Verify AABB, volume, centre, distances, overlap detection, and boundary checks."""
    b1 = RubbleBlock(
        block_id="B01",
        position_m=Position3D(x=1.0, y=2.0, z=0.0),
        dimensions_m=Dimensions3D(length=2.0, width=3.0, height=0.5),
        mass_kg=7200.0,
        concrete_strength_mpa=28.0,
    )
    b2 = RubbleBlock(
        block_id="B02",
        position_m=Position3D(x=2.5, y=2.0, z=0.0),
        dimensions_m=Dimensions3D(length=1.5, width=2.0, height=0.5),
        mass_kg=3600.0,
        concrete_strength_mpa=28.0,
    )
    b3 = RubbleBlock(
        block_id="B03",
        position_m=Position3D(x=6.0, y=2.0, z=0.0),
        dimensions_m=Dimensions3D(length=1.0, width=1.0, height=0.5),
        mass_kg=1200.0,
        concrete_strength_mpa=28.0,
    )

    assert compute_block_volume_m3(b1) == pytest.approx(3.0)
    centre = compute_block_centre_m(b1)
    assert (centre.x, centre.y, centre.z) == pytest.approx((2.0, 3.5, 0.25))

    aabb = get_block_aabb(b1)
    assert (aabb.min_x, aabb.max_x, aabb.min_y, aabb.max_y) == (1.0, 3.0, 2.0, 5.0)

    # b1 overlaps b2 in [2.5, 3.0] x [2.0, 4.0] x [0.0, 0.5] -> vol = 0.5 * 2.0 * 0.5 = 0.5
    assert check_blocks_overlap(b1, b2) is True
    assert check_blocks_overlap(b1, b3) is False
    overlaps = find_overlapping_block_pairs([b1, b2, b3])
    assert len(overlaps) == 1
    assert overlaps[0].overlap_volume_m3 == pytest.approx(0.5)

    assert compute_block_surface_distance_m(b1, b2) == pytest.approx(0.0)
    assert compute_block_surface_distance_m(b1, b3) == pytest.approx(3.0)
    assert compute_centre_distance_m(b1, b3) > 3.0

    # Boundary validation catches out-of-bounds block b3 (x_max=7.0 > 6.0)
    scene = BuildingScene(
        scene_id="bounds_test",
        scene_name="Bounds Test",
        dimensions_m=Dimensions3D(length=6.0, width=6.0, height=3.0),
        blocks=[b1, b2, b3],
    )
    bval = validate_scene_boundaries(scene)
    assert bval.is_valid is False
    assert bval.out_of_bounds_block_ids == ["B03"]


def test_internal_void_detection_excludes_exterior_and_checks_clearance() -> None:
    """Verify internal cavity detection excludes exterior air and evaluates clearances."""
    # Construct a 4m x 4m x 3m room with a roof slab at z=2.0..2.5 and side pillars,
    # plus an out-of-bounds exterior block that must NOT create exterior voids.
    blocks = [
        RubbleBlock(
            block_id="SLAB_ROOF",
            element_type="SLAB",
            position_m=Position3D(x=0.0, y=0.0, z=2.0),
            dimensions_m=Dimensions3D(length=4.0, width=4.0, height=0.5),
            mass_kg=19200.0,
            concrete_strength_mpa=28.0,
        ),
        RubbleBlock(
            block_id="WALL_EAST",
            element_type="BLOCK",
            position_m=Position3D(x=3.5, y=0.0, z=0.0),
            dimensions_m=Dimensions3D(length=0.5, width=4.0, height=2.0),
            mass_kg=9600.0,
            concrete_strength_mpa=28.0,
        ),
        # Exterior block outside building bounds [0..4]
        RubbleBlock(
            block_id="EXT_DEBRIS",
            element_type="BLOCK",
            position_m=Position3D(x=6.0, y=0.0, z=0.0),
            dimensions_m=Dimensions3D(length=1.0, width=2.0, height=2.5),
            mass_kg=12000.0,
            concrete_strength_mpa=25.0,
        ),
    ]
    scene = BuildingScene(
        scene_id="void_box",
        scene_name="Void Box",
        dimensions_m=Dimensions3D(length=4.0, width=4.0, height=3.0),
        blocks=blocks,
    )

    analysis = analyze_scene_geometry(scene, voxel_size_m=0.5)
    assert len(analysis.voids) == 1
    void = analysis.voids[0]

    # Void sits strictly inside [0, 3.5] x [0, 4.0] x [0, 2.0] = 28.0 m^3
    assert void.position_m.x >= 0.0
    assert void.position_m.y >= 0.0
    assert void.position_m.z >= 0.0
    assert void.position_m.x + void.dimensions_m.length <= scene.dimensions_m.length
    assert void.position_m.y + void.dimensions_m.width <= scene.dimensions_m.width
    assert void.position_m.z + void.dimensions_m.height <= scene.dimensions_m.height
    assert void.volume_m3 == pytest.approx(28.0, abs=0.5)

    # Clearance check helper
    wide_open = check_clearance(Dimensions3D(length=0.25, width=1.2, height=1.5), required_clearance_m=0.5)
    assert wide_open.passes_clearance is True
    assert wide_open.accessibility_status == "CANDIDATE_OPENING"

    narrow = check_clearance(Dimensions3D(length=0.25, width=0.35, height=1.5), required_clearance_m=0.5)
    assert narrow.passes_clearance is False
    assert narrow.accessibility_status == "RESTRICTED_SPACE"


def test_defect_classification_and_strength_reduction() -> None:
    """Verify all defect types, strength adjustment math, and CODEBRIM hook."""
    scene = generate_rubble_scene(preset="small_room", seed=42)
    target_block = scene.blocks[0]
    orig_strength = target_block.concrete_strength_mpa

    # Verify reduction ordering: EXPOSED_REBAR > CORROSION > SPALLING > CRACK > UNKNOWN > NONE
    assert compute_strength_reduction_ratio("NONE", 1.0) == 0.0
    assert compute_strength_reduction_ratio("UNKNOWN", 0.5) == pytest.approx(0.075)
    assert compute_strength_reduction_ratio("CRACK", 0.8) == pytest.approx(0.20)
    assert compute_strength_reduction_ratio("SPALLING", 0.8) == pytest.approx(0.28)
    assert compute_strength_reduction_ratio("CORROSION", 0.8) == pytest.approx(0.32)
    assert compute_strength_reduction_ratio("EXPOSED_REBAR", 0.8) == pytest.approx(0.40)

    obs = [
        DefectObservation(
            block_id=target_block.block_id,
            defect_type="EXPOSED_REBAR",
            severity=0.8,
            location=target_block.position_m,
            confidence=0.9,
        )
    ]
    updated_scene, records = apply_defect_observations(scene, obs)
    assert len(records) == 1
    rec = records[0]
    assert rec.estimated_strength_reduction_ratio == pytest.approx(0.40)
    assert rec.resulting_strength_mpa == pytest.approx(orig_strength * 0.60, abs=0.02)

    updated_block = next(b for b in updated_scene.blocks if b.block_id == target_block.block_id)
    assert updated_block.damage_type == "EXPOSED_REBAR"
    assert updated_block.concrete_strength_mpa == rec.resulting_strength_mpa

    # Future CODEBRIM extension hook processes precomputed structured predictions
    second_block = updated_scene.blocks[1]
    updated_2, recs_2 = assess_defects_from_codebrim_predictions(
        updated_scene,
        [
            {
                "block_id": second_block.block_id,
                "defect_type": "SPALLING",
                "severity": 0.5,
                "confidence": 0.85,
                "location": second_block.position_m.model_dump(),
            }
        ],
    )
    assert recs_2[0].source_tag == "codebrim_prediction"
    assert updated_2.metadata["defects"][-1]["defect_type"] == "SPALLING"


def test_missing_scene_and_structure_api_endpoints(tmp_path) -> None:
    """Verify store missing-scene error and all four Phase 5 FastAPI endpoints."""
    # Isolated store check
    isolated_store = LocalStructureStore(storage_dir=tmp_path / "store")
    with pytest.raises(SceneNotFoundError):
        isolated_store.get_scene("missing_scene")

    test_scene_id = "pytest_phase5_room"
    default_structure_store.delete_scene(test_scene_id)
    try:
        # 1. POST /api/structure/generate
        gen_resp = client.post(
            "/api/structure/generate",
            json={
                "preset": "small_room",
                "seed": 42,
                "scene_id": test_scene_id,
            },
        )
        assert gen_resp.status_code == 200
        gen_body = gen_resp.json()
        assert gen_body["scene_id"] == test_scene_id
        assert len(gen_body["blocks"]) >= 10
        first_block_id = gen_body["blocks"][0]["block_id"]
        orig_mpa = gen_body["blocks"][0]["concrete_strength_mpa"]

        # 2. GET /api/structure/{scene_id}
        get_resp = client.get(f"/api/structure/{test_scene_id}")
        assert get_resp.status_code == 200
        assert get_resp.json()["scene_id"] == test_scene_id

        # 3. GET /api/structure/{scene_id}/voids
        voids_resp = client.get(f"/api/structure/{test_scene_id}/voids")
        assert voids_resp.status_code == 200
        voids_body = voids_resp.json()
        assert voids_body["void_count"] >= 1
        assert voids_body["entry_hole_count"] >= 1
        assert "do NOT certify safe human entry" in voids_body["disclaimer"]

        # 4. POST /api/structure/{scene_id}/defects
        defect_resp = client.post(
            f"/api/structure/{test_scene_id}/defects",
            json={
                "observations": [
                    {
                        "block_id": first_block_id,
                        "defect_type": "CRACK",
                        "severity": 0.8,
                        "location": {"x": 0.1, "y": 0.1, "z": 0.5},
                        "confidence": 0.9,
                    }
                ]
            },
        )
        assert defect_resp.status_code == 200
        defect_body = defect_resp.json()
        assert len(defect_body["applied_defects"]) == 1
        assert defect_body["updated_blocks"][0]["concrete_strength_mpa"] < orig_mpa

        # Missing scene returns HTTP 404
        assert client.get("/api/structure/unknown_scene_xyz").status_code == 404
        assert client.get("/api/structure/unknown_scene_xyz/voids").status_code == 404
        assert (
            client.post(
                "/api/structure/unknown_scene_xyz/defects",
                json={
                    "observations": [
                        {
                            "block_id": "B01",
                            "defect_type": "CRACK",
                            "severity": 0.5,
                            "location": {"x": 0.0, "y": 0.0, "z": 0.0},
                        }
                    ]
                },
            ).status_code
            == 404
        )

        # Unknown block returns HTTP 404
        assert (
            client.post(
                f"/api/structure/{test_scene_id}/defects",
                json={
                    "observations": [
                        {
                            "block_id": "NO_SUCH_BLOCK",
                            "defect_type": "SPALLING",
                            "severity": 0.5,
                            "location": {"x": 0.0, "y": 0.0, "z": 0.0},
                        }
                    ]
                },
            ).status_code
            == 404
        )

        # Invalid requests return HTTP 422 / 400
        assert client.post("/api/structure/generate", json={"preset": "invalid_preset"}).status_code == 422
        assert client.post(f"/api/structure/{test_scene_id}/defects", json={"observations": []}).status_code == 422
        assert client.get("/api/structure/bad!id").status_code == 400
    finally:
        default_structure_store.delete_scene(test_scene_id)
