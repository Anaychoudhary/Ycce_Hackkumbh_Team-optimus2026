"""API route definitions for the SUB-SURFACE backend.

Each endpoint validates optional request inputs with Pydantic and returns
temporary mock JSON data so the frontend can integrate right away.
"""

from pathlib import Path
from fastapi import APIRouter, Body, HTTPException, status

try:
    from .defect_analysis import DEFECT_ASSUMPTION_DISCLAIMER, apply_defect_observations
    from .detection import detect_buried_source
    from .detection_models import DetectionThresholds
    from .localization import localize_source_3d
    from .models import (
        AnalyzeRequest,
        AnalyzeResponse,
        ApplyDefectsRequest,
        ApplyDefectsResponse,
        DecoyTestRequest,
        DecoyTestResponse,
        HealthResponse,
        LocalizeRequest,
        LocalizeResponse,
        Point3D,
        RouteRequest,
        RouteResponse,
        ShoringRequest,
        ShoringResponse,
        SimulateRemovalRequest,
        SimulateRemovalResponse,
        StabilityAnalysisRequest,
        StabilityAnalysisResponse,
        StructureGenerateRequest,
        StructureVoidsResponse,
        TDOAPairSummary,
    )
    from .rubble_scene import generate_rubble_scene
    from .signal_processing import (
        SignalProcessingError,
        load_scenario_signals,
        preprocess_waveforms,
    )
    from .stability_analysis import StabilityConfig, analyze_scene_stability
    from .structure_models import BuildingScene
    from .structure_store import (
        InvalidSceneIdError,
        SceneNotFoundError,
        default_structure_store,
    )
    from .tdoa import estimate_all_tdoas
except ImportError:
    from defect_analysis import DEFECT_ASSUMPTION_DISCLAIMER, apply_defect_observations
    from detection import detect_buried_source
    from detection_models import DetectionThresholds
    from localization import localize_source_3d
    from models import (
        AnalyzeRequest,
        AnalyzeResponse,
        ApplyDefectsRequest,
        ApplyDefectsResponse,
        DecoyTestRequest,
        DecoyTestResponse,
        HealthResponse,
        LocalizeRequest,
        LocalizeResponse,
        Point3D,
        RouteRequest,
        RouteResponse,
        ShoringRequest,
        ShoringResponse,
        SimulateRemovalRequest,
        SimulateRemovalResponse,
        StabilityAnalysisRequest,
        StabilityAnalysisResponse,
        StructureGenerateRequest,
        StructureVoidsResponse,
        TDOAPairSummary,
    )
    from rubble_scene import generate_rubble_scene
    from signal_processing import (
        SignalProcessingError,
        load_scenario_signals,
        preprocess_waveforms,
    )
    from stability_analysis import StabilityConfig, analyze_scene_stability
    from structure_models import BuildingScene
    from structure_store import (
        InvalidSceneIdError,
        SceneNotFoundError,
        default_structure_store,
    )
    from tdoa import estimate_all_tdoas

router = APIRouter(prefix="/api", tags=["SUB-SURFACE API"])


@router.get("/health", response_model=HealthResponse)
def get_health() -> HealthResponse:
    """Return service status so clients can verify the backend is online."""
    return HealthResponse(
        status="online",
        project="SUB-SURFACE",
        version="0.1.0",
    )


@router.post("/analyze", response_model=AnalyzeResponse)
def analyze_subsurface(
    payload: AnalyzeRequest | None = Body(default=None),
) -> AnalyzeResponse:
    """Return temporary mock survivor-detection data.

    NOTE: This is static placeholder integration data, not real sensor processing.
    """
    if payload is not None and not payload.sensor_id.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="sensor_id must not be blank.",
        )

    return AnalyzeResponse(
        detected=True,
        position_m=Point3D(x=4.2, y=3.1, z=2.0),
        confidence=0.82,
        status="SURVIVOR_POSSIBLE",
    )


@router.post("/simulate-removal", response_model=SimulateRemovalResponse)
def simulate_removal(
    payload: SimulateRemovalRequest | None = Body(default=None),
) -> SimulateRemovalResponse:
    """Return temporary mock structural displacement data for block removal.

    NOTE: This is static placeholder integration data, not a real structural calculation.
    """
    block_id = "B03"
    if payload is not None:
        cleaned_id = payload.block_id.strip()
        if not cleaned_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="block_id must not be blank.",
            )
        block_id = cleaned_id

    return SimulateRemovalResponse(
        block_id=block_id,
        max_displacement_m=0.067,
        threshold_m=0.05,
        unstable=True,
    )


@router.post("/shoring", response_model=ShoringResponse)
def check_shoring(
    payload: ShoringRequest | None = Body(default=None),
) -> ShoringResponse:
    """Return temporary mock shoring safety factor results.

    NOTE: This is static placeholder integration data, not a real engineering check.
    """
    if payload is not None and not payload.block_id.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="block_id must not be blank.",
        )

    return ShoringResponse(
        factor_of_safety=2.1,
        target_factor_of_safety=2.0,
        passes=True,
    )


@router.post("/route", response_model=RouteResponse)
def plan_route(
    payload: RouteRequest | None = Body(default=None),
) -> RouteResponse:
    """Return temporary mock rescue path data.

    NOTE: This is static placeholder integration data, not real pathfinding.
    """
    _ = payload  # Accepted and validated by Pydantic; unused while returning mock data.
    return RouteResponse(
        found=True,
        distance_m=8.5,
        risk="AMBER",
        path=[
            Point3D(x=0, y=0, z=0),
            Point3D(x=2, y=1, z=0),
            Point3D(x=5, y=4, z=0),
        ],
    )


def _resolve_scenario_directory(payload: LocalizeRequest) -> Path:
    """Resolve and validate a safe scenario directory path without using ground truth."""
    base_dir = (Path(__file__).resolve().parent / "generated_signals").resolve()

    if payload.scenario_dir is not None:
        raw_path = Path(payload.scenario_dir)
        if ".." in raw_path.parts:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="scenario_dir must not contain parent-directory '..' segments.",
            )
        target_dir = raw_path if raw_path.is_absolute() else (base_dir / raw_path)
        return target_dir.resolve()

    if payload.scenario_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Either scenario_id or scenario_dir must be provided.",
        )

    return (base_dir / payload.scenario_id).resolve()


@router.post("/localize", response_model=LocalizeResponse)
def localize_signals(
    payload: LocalizeRequest | None = Body(default=None),
) -> LocalizeResponse:
    """Run Phase 3 signal preprocessing, TDOA estimation, and 3D localization."""
    req = payload or LocalizeRequest()
    scenario_dir = _resolve_scenario_directory(req)

    try:
        loaded = load_scenario_signals(scenario_dir)
        preprocessed = preprocess_waveforms(
            loaded.waveforms,
            demean=True,
            apply_bandpass=req.apply_bandpass,
            low_hz=req.bandpass_low_hz,
            high_hz=req.bandpass_high_hz,
        )
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except SignalProcessingError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    tdoa_estimates = estimate_all_tdoas(
        waveforms=preprocessed,
        wave_velocity_mps=loaded.metadata.wave_velocity_mps,
    )
    loc_result = localize_source_3d(
        sensors=loaded.metadata.sensor_locations,
        tdoa_estimates=tdoa_estimates,
        wave_velocity_mps=loaded.metadata.wave_velocity_mps,
    )

    est_point = (
        Point3D(
            x=loc_result.estimated_position_m.x,
            y=loc_result.estimated_position_m.y,
            z=loc_result.estimated_position_m.z,
        )
        if loc_result.estimated_position_m is not None
        else None
    )

    return LocalizeResponse(
        scenario_name=loaded.metadata.scenario_name,
        success=loc_result.success,
        estimated_position_m=est_point,
        confidence=loc_result.confidence,
        valid_tdoa_pairs=loc_result.valid_tdoa_pairs,
        total_tdoa_pairs=loc_result.total_tdoa_pairs,
        rms_residual_s=loc_result.rms_residual_s,
        diagnostics=loc_result.diagnostics,
        tdoa_estimates=[
            TDOAPairSummary(
                sensor_a=p.sensor_a,
                sensor_b=p.sensor_b,
                tdoa_s=p.tdoa_s,
                correlation_quality=p.correlation_quality,
                is_valid=p.is_valid,
                reason=p.reason,
            )
            for p in tdoa_estimates
        ],
    )


@router.post("/decoy-test", response_model=DecoyTestResponse)
def run_decoy_test(
    payload: DecoyTestRequest | None = Body(default=None),
) -> DecoyTestResponse:
    """Run Phase 4 multi-sensor detection and generator decoy rejection."""
    req = payload or DecoyTestRequest()
    scenario_dir = _resolve_scenario_directory(req)

    try:
        loaded = load_scenario_signals(scenario_dir)
        thresholds = DetectionThresholds(
            apply_bandpass=req.apply_bandpass,
            bandpass_low_hz=req.bandpass_low_hz,
            bandpass_high_hz=req.bandpass_high_hz,
        )
        det = detect_buried_source(
            waveforms=loaded.waveforms,
            sensors=loaded.metadata.sensor_locations,
            wave_velocity_mps=loaded.metadata.wave_velocity_mps,
            scenario_name=loaded.metadata.scenario_name,
            thresholds=thresholds,
        )
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except (SignalProcessingError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    est_point = (
        Point3D(
            x=det.estimated_position_m.x,
            y=det.estimated_position_m.y,
            z=det.estimated_position_m.z,
        )
        if det.estimated_position_m is not None
        else None
    )

    return DecoyTestResponse(
        scenario_name=det.scenario_name,
        classification=det.classification,
        confidence=det.confidence,
        evidence_score=det.evidence_score,
        estimated_position_m=est_point,
        features=det.features,
        sensor_features=det.sensor_features,
        tdoa_estimates=[
            TDOAPairSummary(
                sensor_a=p.sensor_a,
                sensor_b=p.sensor_b,
                tdoa_s=p.tdoa_s,
                correlation_quality=p.correlation_quality,
                is_valid=p.is_valid,
                reason=p.reason,
            )
            for p in det.tdoa_estimates
        ],
        reasons=det.reasons,
        warnings=det.warnings,
    )


# ---------------------------------------------------------------------------
# Phase 5: 3D Rubble Reconstruction & Geometry Endpoints
# ---------------------------------------------------------------------------


def _load_scene_or_http_error(scene_id: str) -> BuildingScene:
    """Fetch a stored BuildingScene or raise a clean 400/404 HTTPException."""
    try:
        return default_structure_store.get_scene(scene_id)
    except InvalidSceneIdError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except SceneNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc


@router.post("/structure/generate", response_model=BuildingScene)
def generate_structure_scene(
    payload: StructureGenerateRequest | None = Body(default=None),
) -> BuildingScene:
    """Generate and persist a deterministic synthetic 3D rubble scene."""
    req = payload or StructureGenerateRequest()
    try:
        scene = generate_rubble_scene(
            preset=req.preset,
            seed=req.seed,
            scene_id=req.scene_id,
            scene_name=req.scene_name,
            voxel_size_m=req.voxel_size_m,
        )
        return default_structure_store.save_scene(scene)
    except (InvalidSceneIdError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.get("/structure/{scene_id}", response_model=BuildingScene)
def get_structure_scene(scene_id: str) -> BuildingScene:
    """Return a complete stored BuildingScene by scene_id."""
    return _load_scene_or_http_error(scene_id)


@router.get("/structure/{scene_id}/voids", response_model=StructureVoidsResponse)
def get_structure_voids(scene_id: str) -> StructureVoidsResponse:
    """Return detected internal voids and candidate entry holes for a scene."""
    scene = _load_scene_or_http_error(scene_id)
    total_void_vol = round(sum(v.volume_m3 for v in scene.voids), 4)
    return StructureVoidsResponse(
        scene_id=scene.scene_id,
        scene_name=scene.scene_name,
        void_count=len(scene.voids),
        entry_hole_count=len(scene.entry_holes),
        total_void_volume_m3=total_void_vol,
        voids=scene.voids,
        entry_holes=scene.entry_holes,
        disclaimer=(
            "Void and entry-hole estimates come from simplified voxel geometry "
            "and do NOT certify safe human entry."
        ),
    )


@router.post("/structure/{scene_id}/defects", response_model=ApplyDefectsResponse)
def post_structure_defects(
    scene_id: str,
    payload: ApplyDefectsRequest,
) -> ApplyDefectsResponse:
    """Apply concrete defect observations to blocks in the specified scene."""
    scene = _load_scene_or_http_error(scene_id)
    try:
        updated_scene, applied_records = apply_defect_observations(
            scene=scene,
            observations=payload.observations,
        )
        saved_scene = default_structure_store.save_scene(updated_scene)
    except KeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    affected_ids = {rec.affected_block_id for rec in applied_records}
    updated_blocks = [b for b in saved_scene.blocks if b.block_id in affected_ids]
    return ApplyDefectsResponse(
        scene_id=saved_scene.scene_id,
        applied_defects=applied_records,
        updated_blocks=updated_blocks,
        disclaimer=DEFECT_ASSUMPTION_DISCLAIMER,
    )


# ---------------------------------------------------------------------------
# Phase 6: Structural Stability & Load Analysis Endpoint
# ---------------------------------------------------------------------------


@router.post("/structure/{scene_id}/stability", response_model=StabilityAnalysisResponse)
def analyze_structure_stability(
    scene_id: str,
    payload: StabilityAnalysisRequest | None = Body(default=None),
) -> StabilityAnalysisResponse:
    """Run simplified block weight, support contact, and load distribution analysis."""
    scene = _load_scene_or_http_error(scene_id)
    cfg = StabilityConfig.model_validate(payload.model_dump()) if payload is not None else StabilityConfig()
    result = analyze_scene_stability(scene=scene, config=cfg)
    return StabilityAnalysisResponse.model_validate(result.model_dump())
