"""CLI script to generate Scenario A and Scenario B synthetic geophone datasets.

Saves CSV waveforms, observable metadata (metadata.json), and separate evaluation
ground truth (ground_truth.json) under `backend/generated_signals/`.
"""

from pathlib import Path

try:
    from .sensor_config import build_scenario_a_config, build_scenario_b_config
    from .signal_generator import export_scenario, generate_signals
except ImportError:
    from sensor_config import build_scenario_a_config, build_scenario_b_config
    from signal_generator import export_scenario, generate_signals


def main(base_output_dir: Path | None = None) -> None:
    """Generate both scenarios and export CSV + JSON files."""
    if base_output_dir is None:
        base_output_dir = Path(__file__).resolve().parent / "generated_signals"

    scenarios = [
        ("Scenario A (Buried source + background & water noise)", build_scenario_a_config(seed=42)),
        ("Scenario B (Empty rubble + generator noise, no source)", build_scenario_b_config(seed=42)),
    ]

    for label, config in scenarios:
        result = generate_signals(config)
        scenario_dir = base_output_dir / config.scenario_name
        exported = export_scenario(result, scenario_dir)

        print(f"=== {label} ===")
        print(f"Output directory: {scenario_dir}")
        print(f"Sensors generated: {[wf.sensor_id for wf in result.waveforms]}")
        print(f"Samples per sensor: {result.metadata.num_samples} ({result.metadata.sampling_frequency_hz} Hz)")
        print(f"Source present: {result.ground_truth.source_present}")
        if result.ground_truth.source_present:
            print(f"True arrival delays (s): {result.ground_truth.true_arrival_delays_s}")
        print(f"Files exported ({len(exported)}): {', '.join(path.name for path in exported.values())}")
        print()


if __name__ == "__main__":
    main()
