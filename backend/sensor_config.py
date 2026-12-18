"""Virtual geophone sensor layout and scenario presets for SUB-SURFACE.

Defines five virtual sensors placed around and atop a simulated collapsed-rubble
site (coordinates in metres, where z <= 0 represents depth below the surface plane).
"""

try:
    from .signal_models import (
        Coordinates3D,
        NoiseConfig,
        PropagationConfig,
        SensorSpec,
        SimulationConfig,
        SourceConfig,
    )
except ImportError:
    from signal_models import (
        Coordinates3D,
        NoiseConfig,
        PropagationConfig,
        SensorSpec,
        SimulationConfig,
        SourceConfig,
    )


def get_default_sensors() -> list[SensorSpec]:
    """Return the five virtual geophone sensors with 3D coordinates in metres."""
    return [
        SensorSpec(sensor_id="G1", coordinates=Coordinates3D(x=0.0, y=0.0, z=0.0)),
        SensorSpec(sensor_id="G2", coordinates=Coordinates3D(x=8.0, y=0.0, z=0.2)),
        SensorSpec(sensor_id="G3", coordinates=Coordinates3D(x=8.0, y=8.0, z=-0.1)),
        SensorSpec(sensor_id="G4", coordinates=Coordinates3D(x=0.0, y=8.0, z=0.3)),
        SensorSpec(sensor_id="G5", coordinates=Coordinates3D(x=4.0, y=4.0, z=0.5)),
    ]


def build_scenario_a_config(seed: int = 42) -> SimulationConfig:
    """Scenario A: Buried vibration source with background and water noise."""
    return SimulationConfig(
        scenario_name="scenario_a",
        sampling_frequency_hz=2000.0,
        duration_s=2.0,
        seed=seed,
        sensors=get_default_sensors(),
        source=SourceConfig(
            enabled=True,
            position=Coordinates3D(x=2.6, y=5.1, z=-2.4),
            pulse_times_s=[0.35, 0.95, 1.55],
            carrier_freq_hz=120.0,
            pulse_decay_rate=18.0,
            amplitude=3.0,
        ),
        propagation=PropagationConfig(
            wave_velocity_mps=500.0,
            attenuation_alpha=0.05,
            geometric_spreading=True,
            min_distance_m=0.5,
        ),
        noise=NoiseConfig(
            background_level=0.06,
            water_level=0.08,
            generator_level=0.0,
            gaussian_level=0.03,
            target_snr_db=None,
        ),
    )


def build_scenario_b_config(seed: int = 42) -> SimulationConfig:
    """Scenario B: Empty rubble with generator noise and NO buried vibration source."""
    return SimulationConfig(
        scenario_name="scenario_b",
        sampling_frequency_hz=2000.0,
        duration_s=2.0,
        seed=seed,
        sensors=get_default_sensors(),
        source=SourceConfig(
            enabled=False,
            position=None,
            amplitude=0.0,
        ),
        propagation=PropagationConfig(
            wave_velocity_mps=500.0,
            attenuation_alpha=0.05,
            geometric_spreading=True,
            min_distance_m=0.5,
        ),
        noise=NoiseConfig(
            background_level=0.06,
            water_level=0.0,
            generator_level=0.22,
            generator_base_freq_hz=50.0,
            gaussian_level=0.03,
            target_snr_db=None,
        ),
    )
