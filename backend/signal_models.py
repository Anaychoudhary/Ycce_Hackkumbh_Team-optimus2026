"""Pydantic data models for Phase 2 synthetic signal generation.

Defines:
- 3D coordinates and virtual geophone sensor specs
- Buried vibration source configuration
- Propagation parameters (simplified homogeneous medium model)
- Noise component configuration (background, water, generator, Gaussian, optional SNR)
- Waveform output structure (per-sensor time and amplitude arrays)
- Safe metadata and separate ground-truth evaluation structures
"""

from typing import Any
import numpy as np
from pydantic import BaseModel, ConfigDict, Field, field_validator


class Coordinates3D(BaseModel):
    """A 3D position in metres (z <= 0 represents depth below the surface plane)."""

    x: float = Field(..., description="X coordinate in metres")
    y: float = Field(..., description="Y coordinate in metres")
    z: float = Field(..., description="Z coordinate in metres")


class SensorSpec(BaseModel):
    """Definition of one virtual geophone sensor."""

    sensor_id: str = Field(..., min_length=1, description="Unique sensor identifier (e.g. G1)")
    coordinates: Coordinates3D = Field(..., description="Sensor 3D coordinates in metres")


class SourceConfig(BaseModel):
    """Configuration for a synthetic buried vibration source."""

    enabled: bool = Field(default=True, description="Whether a buried source is active")
    position: Coordinates3D | None = Field(
        default=None,
        description="True 3D source coordinates in metres (None when no source is present)",
    )
    pulse_times_s: list[float] = Field(
        default_factory=lambda: [0.35, 0.95, 1.55],
        description="Times (seconds) when source vibration pulses begin",
    )
    carrier_freq_hz: float = Field(
        default=120.0,
        gt=0.0,
        description="Dominant vibration frequency of the buried source in Hz",
    )
    pulse_decay_rate: float = Field(
        default=18.0,
        gt=0.0,
        description="Exponential decay rate (1/s) for each damped pulse",
    )
    amplitude: float = Field(
        default=3.0,
        ge=0.0,
        description="Reference source amplitude before distance attenuation",
    )


class PropagationConfig(BaseModel):
    """Simplified signal propagation parameters.

    NOTE: This simplified homogeneous model assumes constant wave speed and
    isotropic spreading + exponential damping. It does NOT reproduce real
    wave propagation in wet reinforced concrete or heterogeneous rubble.
    """

    wave_velocity_mps: float = Field(
        default=500.0,
        gt=0.0,
        description="Effective wave propagation velocity in metres/second",
    )
    attenuation_alpha: float = Field(
        default=0.05,
        ge=0.0,
        description="Exponential attenuation coefficient (1/m)",
    )
    geometric_spreading: bool = Field(
        default=True,
        description="Whether to apply 1/distance geometric amplitude spreading",
    )
    min_distance_m: float = Field(
        default=0.5,
        gt=0.0,
        description="Minimum effective distance (m) to avoid division by zero",
    )


class NoiseConfig(BaseModel):
    """Adjustable synthetic noise components and optional target SNR."""

    background_level: float = Field(
        default=0.08,
        ge=0.0,
        description="Amplitude scale of low-frequency ambient background rumble",
    )
    water_level: float = Field(
        default=0.0,
        ge=0.0,
        description="Amplitude scale of water/flood turbulent flow noise",
    )
    generator_level: float = Field(
        default=0.0,
        ge=0.0,
        description="Amplitude scale of periodic mechanical generator noise",
    )
    generator_base_freq_hz: float = Field(
        default=50.0,
        gt=0.0,
        description="Fundamental frequency (Hz) of generator mechanical hum",
    )
    gaussian_level: float = Field(
        default=0.04,
        ge=0.0,
        description="Standard deviation of uncorrelated white Gaussian sensor noise",
    )
    target_snr_db: float | None = Field(
        default=None,
        description=(
            "Optional target SNR (dB) relative to mean clean signal RMS across sensors. "
            "Ignored when no buried source is enabled."
        ),
    )


class SimulationConfig(BaseModel):
    """Complete configuration for generating a multi-sensor synthetic dataset."""

    scenario_name: str = Field(..., min_length=1, description="Scenario identifier")
    sampling_frequency_hz: float = Field(
        default=2000.0,
        gt=0.0,
        description="Sampling rate in Hz",
    )
    duration_s: float = Field(
        default=2.0,
        gt=0.0,
        description="Total recording duration in seconds",
    )
    seed: int = Field(default=42, description="Random seed for reproducible noise")
    sensors: list[SensorSpec] = Field(
        ...,
        min_length=1,
        description="Virtual geophone sensors with 3D coordinates",
    )
    source: SourceConfig = Field(default_factory=SourceConfig)
    propagation: PropagationConfig = Field(default_factory=PropagationConfig)
    noise: NoiseConfig = Field(default_factory=NoiseConfig)


class SensorWaveform(BaseModel):
    """Generated waveform data for a single virtual geophone sensor."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    sensor_id: str
    coordinates: Coordinates3D
    sampling_frequency_hz: float
    time_s: np.ndarray
    amplitude: np.ndarray

    @field_validator("time_s", "amplitude", mode="before")
    @classmethod
    def _ensure_float_array(cls, value: Any) -> np.ndarray:
        """Convert input sequences into 1D float64 NumPy arrays."""
        return np.asarray(value, dtype=np.float64)


class ScenarioMetadata(BaseModel):
    """Observable metadata saved alongside CSV waveforms (excludes ground-truth coords)."""

    scenario_name: str
    sampling_frequency_hz: float
    duration_s: float
    num_samples: int
    sensor_locations: list[SensorSpec]
    source_depth_m: float | None = Field(
        default=None,
        description="Nominal depth below z=0 surface plane in metres (if source exists)",
    )
    wave_velocity_mps: float
    noise_settings: NoiseConfig
    seed: int
    waveform_files: list[str]
    physical_assumptions: str


class GroundTruthEvaluation(BaseModel):
    """Separate evaluation file containing true source location and delays.

    IMPORTANT: Do NOT pass this file into future localization algorithms.
    """

    scenario_name: str
    source_present: bool
    ground_truth_source_coordinates_m: Coordinates3D | None = None
    source_depth_m: float | None = None
    true_distances_m: dict[str, float] = Field(default_factory=dict)
    true_arrival_delays_s: dict[str, float] = Field(default_factory=dict)


class GeneratedScenarioResult(BaseModel):
    """In-memory bundle returned by the signal generator."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    waveforms: list[SensorWaveform]
    metadata: ScenarioMetadata
    ground_truth: GroundTruthEvaluation
