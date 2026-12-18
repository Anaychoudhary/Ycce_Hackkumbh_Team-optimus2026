"""Automated tests for Phase 6 structural stability and load distribution."""

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

try:
    from .defect_analysis import apply_defect_observations
    from .main import app
    from .rubble_scene import generate_rubble_scene
    from .stability_analysis import (
        StabilityConfig,
        analyze_scene_stability,
        distribute_loads_over_support_graph,
    )
    from .structure_models import (
        BuildingScene,
        DefectObservation,
        Dimensions3D,
        Position3D,
        RubbleBlock,
    )
    from .structure_store import default_structure_store
except ImportError:
    from defect_analysis import apply_defect_observations
    from main import app
    from rubble_scene import generate_rubble_scene
    from stability_analysis import (
        StabilityConfig,
        analyze_scene_stability,
        distribute_loads_over_support_graph,
    )
    from structure_models import (
        BuildingScene,
        DefectObservation,
        Dimensions3D,
        Position3D,
        RubbleBlock,
    )
    from structure_store import default_structure_store

client = TestClient(app)


def _block(
    block_id: str,
    x: float,
    y: float,
    z: float,
    length: float,
    width: float,
    height: float,
    strength_mpa: float = 28.0,
) -> RubbleBlock:
    return RubbleBlock(
        block_id=block_id,
        position_m=Position3D(x=x, y=y, z=z),
        dimensions_m=Dimensions3D(length=length, width=width, height=height),
        mass_kg=length * width * height * 2400.0,
        concrete_strength_mpa=strength_mpa,
    )


def test_block_weight_estimation_and_configurable_density() -> None:
    """Verify volume, assumed density mass, and gravitational self-weight calculation."""
    b1 = _block("B01", 0.0, 0.0, 0.0, 2.0, 1.0, 0.5)  # 1.0 m^3
    scene = BuildingScene(
        scene_id="weight_test",
        scene_name="Weight Test",
        dimensions_m=Dimensions3D(length=5.0, width=5.0, height=5.0),
        blocks=[b1],
    )

    res_default = analyze_scene_stability(scene)
    assert res_default.estimated_total_mass_kg == pytest.approx(2400.0)
    assert res_default.estimated_total_load_n == pytest.approx(2400.0 * 9.81, rel=1e-4)
    assert res_default.overall_risk == "GREEN"

    custom_cfg = StabilityConfig(assumed_density_kg_m3=2000.0, gravity_mps2=10.0)
    res_custom = analyze_scene_stability(scene, config=custom_cfg)
    assert res_custom.estimated_total_mass_kg == pytest.approx(2000.0)
    assert res_custom.estimated_total_load_n == pytest.approx(20000.0)


def test_two_blocks_support_relationship_and_load_transfer() -> None:
    """Verify upper block transfers its full weight onto lower supporting block."""
    lower = _block("LOW", 0.0, 0.0, 0.0, 2.0, 2.0, 1.0)  # 4.0 m^3
    upper = _block("UPP", 0.25, 0.25, 1.0, 1.5, 1.5, 0.5)  # 1.125 m^3
    scene = BuildingScene(
        scene_id="two_stack",
        scene_name="Two Block Stack",
        dimensions_m=Dimensions3D(length=5.0, width=5.0, height=5.0),
        blocks=[lower, upper],
    )

    res = analyze_scene_stability(scene)
    by_id = {b.block_id: b for b in res.block_results}

    assert res.overall_risk == "GREEN"
    assert res.supported_blocks == 2
    assert res.unsupported_blocks == 0
    assert by_id["UPP"].supporting_block_ids == ["LOW"]
    assert by_id["LOW"].supported_block_ids == ["UPP"]
    assert by_id["LOW"].estimated_transferred_load_n == pytest.approx(
        by_id["UPP"].estimated_self_weight_n, rel=1e-3
    )
    assert by_id["LOW"].estimated_total_load_n == pytest.approx(
        by_id["LOW"].estimated_self_weight_n + by_id["UPP"].estimated_self_weight_n,
        rel=1e-3,
    )
    assert len(res.support_relationships) == 1
    assert res.support_relationships[0].connection_verified is False
    assert res.support_relationships[0].contact_type == "FACE_CONTACT"


def test_multiple_supporting_blocks_without_double_counting() -> None:
    """Verify a slab on two columns splits load without double-counting."""
    col_left = _block("COL_L", 0.0, 0.0, 0.0, 1.0, 2.0, 2.0)   # contact area with slab: 1.0 * 2.0 = 2.0
    col_right = _block("COL_R", 3.0, 0.0, 0.0, 1.0, 2.0, 2.0)  # contact area with slab: 1.0 * 2.0 = 2.0
    slab = _block("SLAB", 0.0, 0.0, 2.0, 4.0, 2.0, 0.5)        # 4.0 m^3 resting symmetrically on both
    scene = BuildingScene(
        scene_id="two_cols",
        scene_name="Slab on Two Columns",
        dimensions_m=Dimensions3D(length=5.0, width=5.0, height=5.0),
        blocks=[col_left, col_right, slab],
    )

    res = analyze_scene_stability(scene)
    by_id = {b.block_id: b for b in res.block_results}

    assert res.overall_risk == "GREEN"
    assert sorted(by_id["SLAB"].supporting_block_ids) == ["COL_L", "COL_R"]
    slab_weight = by_id["SLAB"].estimated_self_weight_n
    assert by_id["COL_L"].estimated_transferred_load_n == pytest.approx(0.5 * slab_weight, rel=1e-3)
    assert by_id["COL_R"].estimated_transferred_load_n == pytest.approx(0.5 * slab_weight, rel=1e-3)

    # Total reaction at ground-supported columns equals total weight of all 3 blocks
    ground_reaction_sum = by_id["COL_L"].estimated_total_load_n + by_id["COL_R"].estimated_total_load_n
    assert ground_reaction_sum == pytest.approx(res.estimated_total_load_n, rel=1e-3)


def test_unsupported_block_triggers_red_risk() -> None:
    """Verify floating/unsupported block is detected and classifies scene as RED."""
    base = _block("BASE", 0.0, 0.0, 0.0, 2.0, 2.0, 1.0)
    floating = _block("FLOAT", 3.0, 3.0, 1.5, 1.0, 1.0, 0.5)
    scene = BuildingScene(
        scene_id="unsupported_test",
        scene_name="Unsupported Test",
        dimensions_m=Dimensions3D(length=5.0, width=5.0, height=5.0),
        blocks=[base, floating],
    )

    res = analyze_scene_stability(scene)
    by_id = {b.block_id: b for b in res.block_results}
    assert res.overall_risk == "RED"
    assert res.unsupported_blocks == 1
    assert "UNSUPPORTED_BLOCK" in by_id["FLOAT"].stability_indicators
    assert "UNSUPPORTED_BLOCK" in res.instability_indicators


def test_excessive_overhang_detection() -> None:
    """Verify a beam extending well past a single edge support flags EXCESSIVE_OVERHANG."""
    pillar = _block("PILLAR", 0.0, 0.0, 0.0, 0.8, 1.0, 2.0)
    # Beam spans x=[0.0, 4.0], centre at x=2.0 lies far outside pillar [0.0, 0.8]
    beam = _block("BEAM", 0.0, 0.0, 2.0, 4.0, 1.0, 0.4)
    scene = BuildingScene(
        scene_id="overhang_test",
        scene_name="Overhang Test",
        dimensions_m=Dimensions3D(length=5.0, width=5.0, height=5.0),
        blocks=[pillar, beam],
    )

    res = analyze_scene_stability(scene)
    by_id = {b.block_id: b for b in res.block_results}
    assert res.overall_risk == "RED"
    assert "EXCESSIVE_OVERHANG" in by_id["BEAM"].stability_indicators


def test_contact_tolerance_behavior() -> None:
    """Verify vertical gap within contact_tolerance_m connects while larger gap does not."""
    lower = _block("LOW", 0.0, 0.0, 0.0, 2.0, 2.0, 1.0)
    upper_gap = _block("UPP", 0.25, 0.25, 1.03, 1.5, 1.5, 0.5)  # 3 cm gap
    scene = BuildingScene(
        scene_id="tol_test",
        scene_name="Tolerance Test",
        dimensions_m=Dimensions3D(length=5.0, width=5.0, height=5.0),
        blocks=[lower, upper_gap],
    )

    res_loose = analyze_scene_stability(scene, config=StabilityConfig(contact_tolerance_m=0.05))
    assert res_loose.unsupported_blocks == 0
    assert res_loose.overall_risk == "GREEN"

    res_strict = analyze_scene_stability(scene, config=StabilityConfig(contact_tolerance_m=0.01))
    assert res_strict.unsupported_blocks == 1
    assert res_strict.overall_risk == "RED"


def test_empty_scene_and_invalid_config() -> None:
    """Verify empty scenes return safe YELLOW warning and invalid configs fail validation."""
    empty_scene = BuildingScene(
        scene_id="empty_scene",
        scene_name="Empty Scene",
        dimensions_m=Dimensions3D(length=5.0, width=5.0, height=5.0),
        blocks=[],
    )
    res = analyze_scene_stability(empty_scene)
    assert res.overall_risk == "YELLOW"
    assert res.total_blocks == 0
    assert "EMPTY_SCENE" in res.instability_indicators
    assert len(res.warnings) >= 1

    with pytest.raises(ValidationError):
        StabilityConfig(assumed_density_kg_m3=-100.0)


def test_cyclic_and_ambiguous_support_relationships() -> None:
    """Verify cycles are detected without infinite recursion and deep overlaps are flagged."""
    # Direct unit test of cycle-safe load distribution helper (A <-> B cycle)
    transferred, _, cycle_ids = distribute_loads_over_support_graph(
        self_weights_n={"A": 1000.0, "B": 1000.0, "C": 500.0},
        support_weights={"A": {"B": 1.0}, "B": {"A": 1.0}, "C": {}},
    )
    assert set(cycle_ids) == {"A", "B"}
    assert transferred["C"] == 0.0

    # Scene-level ambiguous overlapping coplanar blocks (1.0 m vertical overlap > 0.45 m)
    b1 = _block("B01", 0.0, 0.0, 0.0, 2.0, 2.0, 1.5)
    b2 = _block("B02", 1.0, 0.0, 0.0, 2.0, 2.0, 1.5)
    scene = BuildingScene(
        scene_id="ambig_overlap",
        scene_name="Ambiguous Overlap",
        dimensions_m=Dimensions3D(length=5.0, width=5.0, height=5.0),
        blocks=[b1, b2],
    )
    res = analyze_scene_stability(scene)
    assert res.overall_risk == "YELLOW"
    assert "AMBIGUOUS_OVERLAPPING_GEOMETRY" in res.instability_indicators
    assert len(res.warnings) >= 1


def test_defect_escalation_affects_risk_classification() -> None:
    """Verify severe defects on a supporting block escalate stability risk."""
    lower = _block("LOW", 0.0, 0.0, 0.0, 2.0, 2.0, 1.0, strength_mpa=20.0)
    upper = _block("UPP", 0.25, 0.25, 1.0, 1.5, 1.5, 0.5, strength_mpa=28.0)
    scene = BuildingScene(
        scene_id="defect_risk",
        scene_name="Defect Risk",
        dimensions_m=Dimensions3D(length=5.0, width=5.0, height=5.0),
        blocks=[lower, upper],
    )

    # Without defects -> GREEN
    assert analyze_scene_stability(scene).overall_risk == "GREEN"

    # Apply severe EXPOSED_REBAR (severity=0.9 -> 45% strength drop, 20 -> 11 MPa < 12 MPa) to load-bearing LOW
    damaged_scene, _ = apply_defect_observations(
        scene,
        [
            DefectObservation(
                block_id="LOW",
                defect_type="EXPOSED_REBAR",
                severity=0.9,
                location=Position3D(x=0.5, y=0.5, z=0.5),
                confidence=0.95,
            )
        ],
    )
    damaged_res = analyze_scene_stability(damaged_scene)
    assert damaged_res.overall_risk == "RED"
    assert "SEVERE_CONCRETE_DEFECT" in damaged_res.instability_indicators


def test_stability_api_endpoint_and_errors() -> None:
    """Verify POST /api/structure/{scene_id}/stability responses and error handling."""
    scene_id = "pytest_phase6_stability"
    default_structure_store.delete_scene(scene_id)
    try:
        gen_resp = client.post(
            "/api/structure/generate",
            json={"preset": "small_room", "seed": 42, "scene_id": scene_id},
        )
        assert gen_resp.status_code == 200

        stab_resp = client.post(f"/api/structure/{scene_id}/stability")
        assert stab_resp.status_code == 200
        body = stab_resp.json()
        assert body["scene_id"] == scene_id
        assert body["overall_risk"] in {"GREEN", "YELLOW", "RED"}
        assert body["total_blocks"] == len(gen_resp.json()["blocks"])
        assert body["supported_blocks"] + body["unsupported_blocks"] == body["total_blocks"]
        assert len(body["block_results"]) == body["total_blocks"]
        assert "assumptions" in body and len(body["assumptions"]) > 0
        assert "Does NOT certify structural safety" in body["disclaimer"]

        # Custom density override changes total mass & load proportionally
        custom_resp = client.post(
            f"/api/structure/{scene_id}/stability",
            json={"assumed_density_kg_m3": 1200.0},
        )
        assert custom_resp.status_code == 200
        assert custom_resp.json()["estimated_total_mass_kg"] == pytest.approx(
            0.5 * body["estimated_total_mass_kg"], rel=1e-3
        )

        # Missing scene -> 404
        assert client.post("/api/structure/missing_scene_xyz/stability").status_code == 404
        # Invalid scene_id -> 400
        assert client.post("/api/structure/bad!id/stability").status_code == 400
        # Invalid override -> 422
        assert (
            client.post(
                f"/api/structure/{scene_id}/stability",
                json={"assumed_density_kg_m3": -10.0},
            ).status_code
            == 422
        )
    finally:
        default_structure_store.delete_scene(scene_id)
