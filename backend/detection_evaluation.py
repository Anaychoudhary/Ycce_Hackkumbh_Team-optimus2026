"""Phase 4 evaluation module and reproducible benchmark suite for SUB-SURFACE.

IMPORTANT:
Only this evaluation module handles ground-truth labels (`source_present`,
expected decoy/noise categories, and `ground_truth.json`). Ground-truth
labels are NEVER passed into the operational detector (`detection.py`).

Metric definitions:
- Positive prediction: classification == "POSSIBLE_BURIED_SOURCE"
- Negative prediction: classification in {"GENERATOR_NOISE", "NO_DETECTION"}
- Ambiguous prediction: classification == "AMBIGUOUS_SIGNAL"
  (counted separately as `ambiguous_cases`; does NOT trigger a false-positive
  buried-source alarm, while reducing recall if a true source is labeled ambiguous).
- TP: source_present is True  and classification == "POSSIBLE_BURIED_SOURCE"
- FP: source_present is False and classification == "POSSIBLE_BURIED_SOURCE"
- TN: source_present is False and classification in {"GENERATOR_NOISE", "NO_DETECTION"}
- FN: source_present is True  and classification != "POSSIBLE_BURIED_SOURCE"
- Precision = TP / (TP + FP)  (0.0 if TP + FP == 0)
- Recall    = TP / (TP + FN)  (0.0 if TP + FN == 0)
- F1 Score  = 2 * Precision * Recall / (Precision + Recall)
- False Alarm Rate (decoy/empty-rubble) = FP / total_negative_cases
"""

from collections import defaultdict
from pathlib import Path
from pydantic import BaseModel, Field

try:
    from .detection import detect_buried_source, detect_from_scenario_dir
    from .detection_models import DetectionClassification, DetectionThresholds
    from .localization_evaluation import load_ground_truth
    from .sensor_config import (
        build_scenario_a_config,
        build_scenario_b_config,
        get_default_sensors,
    )
    from .signal_generator import generate_signals
    from .signal_models import (
        Coordinates3D,
        NoiseConfig,
        PropagationConfig,
        SimulationConfig,
        SourceConfig,
    )
except ImportError:
    from detection import detect_buried_source, detect_from_scenario_dir
    from detection_models import DetectionClassification, DetectionThresholds
    from localization_evaluation import load_ground_truth
    from sensor_config import (
        build_scenario_a_config,
        build_scenario_b_config,
        get_default_sensors,
    )
    from signal_generator import generate_signals
    from signal_models import (
        Coordinates3D,
        NoiseConfig,
        PropagationConfig,
        SimulationConfig,
        SourceConfig,
    )


class BenchmarkScenarioCase(BaseModel):
    """One reproducible synthetic evaluation case with ground-truth metadata."""

    case_id: str
    noise_condition: str
    expected_source_present: bool
    config: SimulationConfig


class CaseEvaluationResult(BaseModel):
    """Per-case detection result paired with ground-truth label for scoring."""

    case_id: str
    noise_condition: str
    expected_source_present: bool
    predicted_classification: DetectionClassification
    confidence: float
    evidence_score: float
    outcome: str  # TP, FP, TN, FN, or AMBIGUOUS_ON_NEGATIVE
    reasons: list[str]


class ConditionBreakdown(BaseModel):
    """Detection statistics grouped by noise condition."""

    noise_condition: str
    total_cases: int
    positive_ground_truth: int
    negative_ground_truth: int
    possible_buried_source_count: int
    generator_noise_count: int
    ambiguous_count: int
    no_detection_count: int
    detection_rate: float = Field(
        ...,
        description="Fraction of cases classified as POSSIBLE_BURIED_SOURCE",
    )
    correct_rate: float = Field(
        ...,
        description="Fraction matching ground-truth presence (TP on positives, TN on negatives)",
    )


class DetectionEvaluationSummary(BaseModel):
    """Aggregate Phase 4 detection metrics across a benchmark suite."""

    total_cases: int
    positive_cases: int
    negative_cases: int
    true_positives: int
    false_positives: int
    true_negatives: int
    false_negatives: int
    ambiguous_cases: int
    ambiguous_on_positive: int
    ambiguous_on_negative: int
    precision: float
    recall: float
    f1_score: float
    false_alarm_rate: float
    condition_breakdown: list[ConditionBreakdown]
    case_results: list[CaseEvaluationResult]


def build_phase4_benchmark_suite() -> list[BenchmarkScenarioCase]:
    """Build 32 reproducible synthetic cases (16 source-positive, 16 empty-rubble/decoy).

    Varies positions, carrier frequencies, pulse timings, wave velocities,
    noise mixes (background, water, generator harmonics, Gaussian), and seeds.
    """
    sensors = get_default_sensors()
    cases: list[BenchmarkScenarioCase] = []

    # -----------------------------------------------------------------------
    # 16 Source-Positive Cases
    # -----------------------------------------------------------------------
    # 1-4: Buried source + background noise (varying positions, freqs, seeds)
    pos_bg_specs = [
        ("pos_bg_01", Coordinates3D(x=2.6, y=5.1, z=-2.4), 120.0, 0.08, 0.03, 101),
        ("pos_bg_02", Coordinates3D(x=5.8, y=2.4, z=-1.8), 105.0, 0.10, 0.04, 102),
        ("pos_bg_03", Coordinates3D(x=1.5, y=2.2, z=-3.0), 145.0, 0.12, 0.04, 103),
        ("pos_bg_04", Coordinates3D(x=6.2, y=6.0, z=-2.1), 165.0, 0.09, 0.03, 104),
    ]
    for cid, pos, freq, bg_lvl, g_lvl, seed in pos_bg_specs:
        cases.append(
            BenchmarkScenarioCase(
                case_id=cid,
                noise_condition="source_plus_background",
                expected_source_present=True,
                config=SimulationConfig(
                    scenario_name=cid,
                    sampling_frequency_hz=2000.0,
                    duration_s=2.0,
                    seed=seed,
                    sensors=sensors,
                    source=SourceConfig(
                        enabled=True,
                        position=pos,
                        pulse_times_s=[0.30, 0.90, 1.50],
                        carrier_freq_hz=freq,
                        pulse_decay_rate=18.0,
                        amplitude=3.0,
                    ),
                    propagation=PropagationConfig(wave_velocity_mps=500.0),
                    noise=NoiseConfig(
                        background_level=bg_lvl,
                        water_level=0.0,
                        generator_level=0.0,
                        gaussian_level=g_lvl,
                    ),
                ),
            )
        )

    # 5-8: Buried source + background + water/flood noise (including Scenario A)
    scen_a = build_scenario_a_config(seed=42)
    scen_a.scenario_name = "pos_water_01_scenario_a"
    cases.append(
        BenchmarkScenarioCase(
            case_id="pos_water_01_scenario_a",
            noise_condition="source_plus_water_and_background",
            expected_source_present=True,
            config=scen_a,
        )
    )
    pos_water_specs = [
        ("pos_water_02", Coordinates3D(x=4.8, y=5.7, z=-2.6), 115.0, 0.11, 202),
        ("pos_water_03", Coordinates3D(x=2.1, y=6.3, z=-1.9), 135.0, 0.12, 203),
        ("pos_water_04", Coordinates3D(x=5.0, y=3.0, z=-2.8), 155.0, 0.10, 204),
    ]
    for cid, pos, freq, water_lvl, seed in pos_water_specs:
        cases.append(
            BenchmarkScenarioCase(
                case_id=cid,
                noise_condition="source_plus_water_and_background",
                expected_source_present=True,
                config=SimulationConfig(
                    scenario_name=cid,
                    sampling_frequency_hz=2000.0,
                    duration_s=2.0,
                    seed=seed,
                    sensors=sensors,
                    source=SourceConfig(
                        enabled=True,
                        position=pos,
                        pulse_times_s=[0.35, 0.95, 1.55],
                        carrier_freq_hz=freq,
                        pulse_decay_rate=17.0,
                        amplitude=3.1,
                    ),
                    propagation=PropagationConfig(wave_velocity_mps=500.0),
                    noise=NoiseConfig(
                        background_level=0.07,
                        water_level=water_lvl,
                        generator_level=0.0,
                        gaussian_level=0.03,
                    ),
                ),
            )
        )

    # 9-12: Buried source combined with generator noise (decoy + real survivor!)
    pos_gen_specs = [
        ("pos_gen_01", Coordinates3D(x=3.2, y=4.6, z=-2.2), 120.0, 50.0, 0.22, 301),
        ("pos_gen_02", Coordinates3D(x=5.5, y=4.2, z=-2.5), 135.0, 60.0, 0.25, 302),
        ("pos_gen_03", Coordinates3D(x=2.4, y=3.4, z=-2.0), 110.0, 50.0, 0.30, 303),
        ("pos_gen_04", Coordinates3D(x=4.4, y=6.2, z=-2.7), 160.0, 55.0, 0.20, 304),
    ]
    for cid, pos, freq, gen_freq, gen_lvl, seed in pos_gen_specs:
        cases.append(
            BenchmarkScenarioCase(
                case_id=cid,
                noise_condition="source_plus_generator",
                expected_source_present=True,
                config=SimulationConfig(
                    scenario_name=cid,
                    sampling_frequency_hz=2000.0,
                    duration_s=2.0,
                    seed=seed,
                    sensors=sensors,
                    source=SourceConfig(
                        enabled=True,
                        position=pos,
                        pulse_times_s=[0.35, 0.95, 1.55],
                        carrier_freq_hz=freq,
                        pulse_decay_rate=18.0,
                        amplitude=3.2,
                    ),
                    propagation=PropagationConfig(wave_velocity_mps=500.0),
                    noise=NoiseConfig(
                        background_level=0.05,
                        water_level=0.04,
                        generator_level=gen_lvl,
                        generator_base_freq_hz=gen_freq,
                        gaussian_level=0.03,
                    ),
                ),
            )
        )

    # 13-16: Weak buried source with noise (lower amplitude / deeper burial)
    weak_pos_specs = [
        ("pos_weak_01", Coordinates3D(x=3.5, y=4.2, z=-2.5), 125.0, 1.6, 0.05, 401),
        ("pos_weak_02", Coordinates3D(x=4.6, y=3.5, z=-3.2), 115.0, 1.8, 0.05, 402),
        ("pos_weak_03", Coordinates3D(x=2.8, y=5.0, z=-2.2), 140.0, 1.4, 0.04, 403),
        ("pos_weak_04", Coordinates3D(x=4.0, y=4.8, z=-3.5), 130.0, 1.5, 0.04, 404),
    ]
    for cid, pos, freq, amp, water_lvl, seed in weak_pos_specs:
        cases.append(
            BenchmarkScenarioCase(
                case_id=cid,
                noise_condition="weak_source_plus_noise",
                expected_source_present=True,
                config=SimulationConfig(
                    scenario_name=cid,
                    sampling_frequency_hz=2000.0,
                    duration_s=2.0,
                    seed=seed,
                    sensors=sensors,
                    source=SourceConfig(
                        enabled=True,
                        position=pos,
                        pulse_times_s=[0.40, 1.00, 1.60],
                        carrier_freq_hz=freq,
                        pulse_decay_rate=18.0,
                        amplitude=amp,
                    ),
                    propagation=PropagationConfig(wave_velocity_mps=500.0),
                    noise=NoiseConfig(
                        background_level=0.05,
                        water_level=water_lvl,
                        generator_level=0.0,
                        gaussian_level=0.03,
                    ),
                ),
            )
        )

    # -----------------------------------------------------------------------
    # 16 Empty-Rubble / Decoy Negative Cases
    # -----------------------------------------------------------------------
    # 17-20: Empty rubble + stationary periodic generator hum (including Scenario B)
    scen_b = build_scenario_b_config(seed=42)
    scen_b.scenario_name = "neg_gen_01_scenario_b"
    cases.append(
        BenchmarkScenarioCase(
            case_id="neg_gen_01_scenario_b",
            noise_condition="empty_generator_decoy",
            expected_source_present=False,
            config=scen_b,
        )
    )
    neg_gen_specs = [
        ("neg_gen_02", 60.0, 0.30, 0.06, 502),
        ("neg_gen_03", 45.0, 0.18, 0.08, 503),
        ("neg_gen_04", 55.0, 0.35, 0.05, 504),
    ]
    for cid, gen_freq, gen_lvl, bg_lvl, seed in neg_gen_specs:
        cases.append(
            BenchmarkScenarioCase(
                case_id=cid,
                noise_condition="empty_generator_decoy",
                expected_source_present=False,
                config=SimulationConfig(
                    scenario_name=cid,
                    sampling_frequency_hz=2000.0,
                    duration_s=2.0,
                    seed=seed,
                    sensors=sensors,
                    source=SourceConfig(enabled=False, position=None, amplitude=0.0),
                    propagation=PropagationConfig(wave_velocity_mps=500.0),
                    noise=NoiseConfig(
                        background_level=bg_lvl,
                        water_level=0.0,
                        generator_level=gen_lvl,
                        generator_base_freq_hz=gen_freq,
                        gaussian_level=0.03,
                    ),
                ),
            )
        )

    # 21-24: Empty rubble + water/flood noise
    neg_water_specs = [
        ("neg_water_01", 0.10, 0.06, 0.03, 601),
        ("neg_water_02", 0.18, 0.08, 0.04, 602),
        ("neg_water_03", 0.25, 0.05, 0.05, 603),
        ("neg_water_04", 0.14, 0.10, 0.03, 604),
    ]
    for cid, water_lvl, bg_lvl, g_lvl, seed in neg_water_specs:
        cases.append(
            BenchmarkScenarioCase(
                case_id=cid,
                noise_condition="empty_water_noise",
                expected_source_present=False,
                config=SimulationConfig(
                    scenario_name=cid,
                    sampling_frequency_hz=2000.0,
                    duration_s=2.0,
                    seed=seed,
                    sensors=sensors,
                    source=SourceConfig(enabled=False, position=None, amplitude=0.0),
                    propagation=PropagationConfig(wave_velocity_mps=500.0),
                    noise=NoiseConfig(
                        background_level=bg_lvl,
                        water_level=water_lvl,
                        generator_level=0.0,
                        gaussian_level=g_lvl,
                    ),
                ),
            )
        )

    # 25-28: Generator noise combined with water noise (no buried source)
    neg_gen_water_specs = [
        ("neg_gen_water_01", 50.0, 0.22, 0.10, 701),
        ("neg_gen_water_02", 60.0, 0.28, 0.14, 702),
        ("neg_gen_water_03", 50.0, 0.18, 0.18, 703),
        ("neg_gen_water_04", 48.0, 0.25, 0.12, 704),
    ]
    for cid, gen_freq, gen_lvl, water_lvl, seed in neg_gen_water_specs:
        cases.append(
            BenchmarkScenarioCase(
                case_id=cid,
                noise_condition="empty_generator_plus_water",
                expected_source_present=False,
                config=SimulationConfig(
                    scenario_name=cid,
                    sampling_frequency_hz=2000.0,
                    duration_s=2.0,
                    seed=seed,
                    sensors=sensors,
                    source=SourceConfig(enabled=False, position=None, amplitude=0.0),
                    propagation=PropagationConfig(wave_velocity_mps=500.0),
                    noise=NoiseConfig(
                        background_level=0.06,
                        water_level=water_lvl,
                        generator_level=gen_lvl,
                        generator_base_freq_hz=gen_freq,
                        gaussian_level=0.04,
                    ),
                ),
            )
        )

    # 29-32: Empty rubble with background + Gaussian noise only (quiet / ambient)
    neg_ambient_specs = [
        ("neg_ambient_01", 0.05, 0.02, 801),
        ("neg_ambient_02", 0.10, 0.04, 802),
        ("neg_ambient_03", 0.02, 0.01, 803),
        ("neg_ambient_04", 0.08, 0.06, 804),
    ]
    for cid, bg_lvl, g_lvl, seed in neg_ambient_specs:
        cases.append(
            BenchmarkScenarioCase(
                case_id=cid,
                noise_condition="empty_background_only",
                expected_source_present=False,
                config=SimulationConfig(
                    scenario_name=cid,
                    sampling_frequency_hz=2000.0,
                    duration_s=2.0,
                    seed=seed,
                    sensors=sensors,
                    source=SourceConfig(enabled=False, position=None, amplitude=0.0),
                    propagation=PropagationConfig(wave_velocity_mps=500.0),
                    noise=NoiseConfig(
                        background_level=bg_lvl,
                        water_level=0.0,
                        generator_level=0.0,
                        gaussian_level=g_lvl,
                    ),
                ),
            )
        )

    return cases


def evaluate_detection_suite(
    cases: list[BenchmarkScenarioCase] | None = None,
    thresholds: DetectionThresholds | None = None,
) -> DetectionEvaluationSummary:
    """Run operational detection on benchmark cases and score against ground truth."""
    suite = cases if cases is not None else build_phase4_benchmark_suite()

    tp = fp = tn = fn = 0
    ambiguous_cases = 0
    ambiguous_on_pos = 0
    ambiguous_on_neg = 0

    case_results: list[CaseEvaluationResult] = []
    by_condition: dict[str, list[CaseEvaluationResult]] = defaultdict(list)

    for case in suite:
        generated = generate_signals(case.config)
        # Operational detector sees ONLY waveforms, sensor locations, and velocity
        det = detect_buried_source(
            waveforms=generated.waveforms,
            sensors=generated.metadata.sensor_locations,
            wave_velocity_mps=generated.metadata.wave_velocity_mps,
            scenario_name=case.case_id,
            thresholds=thresholds,
        )

        pred = det.classification
        is_positive_pred = pred == "POSSIBLE_BURIED_SOURCE"
        is_ambiguous = pred == "AMBIGUOUS_SIGNAL"

        if is_ambiguous:
            ambiguous_cases += 1

        if case.expected_source_present:
            if is_positive_pred:
                tp += 1
                outcome = "TP"
            else:
                fn += 1
                outcome = "FN"
                if is_ambiguous:
                    ambiguous_on_pos += 1
        else:
            if is_positive_pred:
                fp += 1
                outcome = "FP"
            elif is_ambiguous:
                ambiguous_on_neg += 1
                outcome = "AMBIGUOUS_ON_NEGATIVE"
            else:
                tn += 1
                outcome = "TN"

        item = CaseEvaluationResult(
            case_id=case.case_id,
            noise_condition=case.noise_condition,
            expected_source_present=case.expected_source_present,
            predicted_classification=pred,
            confidence=det.confidence,
            evidence_score=det.evidence_score,
            outcome=outcome,
            reasons=det.reasons,
        )
        case_results.append(item)
        by_condition[case.noise_condition].append(item)

    positive_cases = sum(1 for c in suite if c.expected_source_present)
    negative_cases = len(suite) - positive_cases

    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1_score = (
        2.0 * precision * recall / (precision + recall)
        if (precision + recall) > 0
        else 0.0
    )
    false_alarm_rate = fp / negative_cases if negative_cases > 0 else 0.0

    breakdown: list[ConditionBreakdown] = []
    for cond, items in by_condition.items():
        pos_gt = sum(1 for x in items if x.expected_source_present)
        neg_gt = len(items) - pos_gt
        pbs_count = sum(1 for x in items if x.predicted_classification == "POSSIBLE_BURIED_SOURCE")
        gen_count = sum(1 for x in items if x.predicted_classification == "GENERATOR_NOISE")
        amb_count = sum(1 for x in items if x.predicted_classification == "AMBIGUOUS_SIGNAL")
        nodet_count = sum(1 for x in items if x.predicted_classification == "NO_DETECTION")
        correct_count = sum(1 for x in items if x.outcome in {"TP", "TN"})
        breakdown.append(
            ConditionBreakdown(
                noise_condition=cond,
                total_cases=len(items),
                positive_ground_truth=pos_gt,
                negative_ground_truth=neg_gt,
                possible_buried_source_count=pbs_count,
                generator_noise_count=gen_count,
                ambiguous_count=amb_count,
                no_detection_count=nodet_count,
                detection_rate=round(pbs_count / len(items), 4),
                correct_rate=round(correct_count / len(items), 4),
            )
        )

    return DetectionEvaluationSummary(
        total_cases=len(suite),
        positive_cases=positive_cases,
        negative_cases=negative_cases,
        true_positives=tp,
        false_positives=fp,
        true_negatives=tn,
        false_negatives=fn,
        ambiguous_cases=ambiguous_cases,
        ambiguous_on_positive=ambiguous_on_pos,
        ambiguous_on_negative=ambiguous_on_neg,
        precision=round(precision, 4),
        recall=round(recall, 4),
        f1_score=round(f1_score, 4),
        false_alarm_rate=round(false_alarm_rate, 4),
        condition_breakdown=breakdown,
        case_results=case_results,
    )


def evaluate_exported_scenario_dir(
    scenario_dir: Path | str,
    thresholds: DetectionThresholds | None = None,
) -> CaseEvaluationResult:
    """Evaluate a saved scenario directory by running detection then reading ground_truth.json."""
    det = detect_from_scenario_dir(scenario_dir, thresholds=thresholds)
    gt = load_ground_truth(scenario_dir)

    if gt.source_present:
        outcome = "TP" if det.classification == "POSSIBLE_BURIED_SOURCE" else "FN"
    else:
        if det.classification == "POSSIBLE_BURIED_SOURCE":
            outcome = "FP"
        elif det.classification == "AMBIGUOUS_SIGNAL":
            outcome = "AMBIGUOUS_ON_NEGATIVE"
        else:
            outcome = "TN"

    return CaseEvaluationResult(
        case_id=gt.scenario_name,
        noise_condition="exported_scenario",
        expected_source_present=gt.source_present,
        predicted_classification=det.classification,
        confidence=det.confidence,
        evidence_score=det.evidence_score,
        outcome=outcome,
        reasons=det.reasons,
    )
