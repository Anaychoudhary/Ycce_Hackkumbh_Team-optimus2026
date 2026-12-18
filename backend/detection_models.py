"""Pydantic models for Phase 4 multi-sensor detection and generator decoy rejection."""

from typing import Literal
from pydantic import BaseModel, Field

try:
    from .signal_models import Coordinates3D
    from .tdoa import TDOAPairEstimate
except ImportError:
    from signal_models import Coordinates3D
    from tdoa import TDOAPairEstimate

DetectionClassification = Literal[
    "POSSIBLE_BURIED_SOURCE",
    "GENERATOR_NOISE",
    "AMBIGUOUS_SIGNAL",
    "NO_DETECTION",
]


class DetectionThresholds(BaseModel):
    """Documented, explainable thresholds for the rule-based multi-sensor detector."""

    # Signal-processing band-pass window for transient buried-source analysis
    apply_bandpass: bool = True
    bandpass_low_hz: float = Field(default=70.0, gt=0.0)
    bandpass_high_hz: float = Field(default=220.0, gt=0.0)

    # Channel activity and data-sufficiency thresholds
    min_active_rms: float = Field(
        default=1e-4,
        ge=0.0,
        description="Minimum demeaned RMS for a sensor channel to count as active",
    )
    min_active_sensors: int = Field(
        default=3,
        ge=1,
        description="Minimum active sensors required for multi-sensor buried-source detection",
    )
    min_agreeing_sensors: int = Field(
        default=3,
        ge=1,
        description="Minimum sensors participating in valid, consistent TDOA pairs",
    )

    # Transient burst SNR & residual energy thresholds (computed after harmonic suppression)
    min_burst_snr_db: float = Field(
        default=6.5,
        description="Minimum burst-to-noise-floor SNR (dB) per agreeing sensor",
    )
    min_residual_rms: float = Field(
        default=0.008,
        ge=0.0,
        description="Minimum post-suppression band-pass RMS to distinguish real bursts from floor noise",
    )
    ambiguous_burst_snr_db: float = Field(
        default=5.8,
        description="Borderline burst SNR (dB) that triggers AMBIGUOUS_SIGNAL when partial cues exist",
    )

    # Generator-harmonic decoy detection thresholds
    spectral_peak_ratio: float = Field(
        default=5.5,
        gt=1.0,
        description="FFT peak-to-local-median magnitude ratio to flag narrowband stationary lines",
    )
    min_harmonic_energy_fraction: float = Field(
        default=0.35,
        ge=0.0,
        le=1.0,
        description="Minimum fraction of demeaned energy in narrowband harmonics to classify generator hum",
    )
    min_sensors_with_harmonics: int = Field(
        default=2,
        ge=1,
        description="Minimum sensors exhibiting harmonic comb patterns to flag GENERATOR_NOISE",
    )

    # Multi-sensor TDOA correlation and geometric consistency thresholds
    min_tdoa_correlation: float = Field(default=0.30, ge=0.0, le=1.0)
    min_periodicity_ratio: float = Field(default=1.25, ge=1.0)
    min_valid_tdoa_pairs: int = Field(default=4, ge=1)
    max_tdoa_rms_residual_s: float = Field(default=0.0015, gt=0.0)


class SensorFeatureSummary(BaseModel):
    """Extracted time and frequency-domain features for a single sensor channel."""

    sensor_id: str
    is_active: bool
    rms_energy: float
    bandpass_rms: float
    residual_rms: float
    estimated_snr_db: float
    dominant_freq_hz: float | None = None
    harmonic_peaks_hz: list[float] = Field(default_factory=list)
    harmonic_comb_count: int = 0
    harmonic_energy_fraction: float = Field(default=0.0, ge=0.0, le=1.0)
    crest_factor: float = 0.0
    excess_kurtosis: float = 0.0


class DetectionFeatures(BaseModel):
    """Multi-sensor aggregated features used for explainable classification."""

    num_total_sensors: int
    num_active_sensors: int
    mean_rms_energy: float
    mean_bandpass_rms: float
    mean_residual_rms: float
    mean_snr_db: float
    max_snr_db: float
    sensors_above_snr_threshold: int
    sensors_with_generator_harmonics: int
    mean_harmonic_energy_fraction: float
    valid_tdoa_pairs: int
    total_tdoa_pairs: int
    mean_correlation_quality: float
    agreeing_sensors: int
    tdoa_consistent: bool
    tdoa_rms_residual_s: float | None = None


class DetectionResult(BaseModel):
    """Operational Phase 4 multi-sensor detection output (ground-truth free)."""

    scenario_name: str
    classification: DetectionClassification
    confidence: float = Field(..., ge=0.0, le=1.0)
    evidence_score: float = Field(..., ge=0.0, le=1.0)
    estimated_position_m: Coordinates3D | None = None
    features: DetectionFeatures
    sensor_features: list[SensorFeatureSummary]
    tdoa_estimates: list[TDOAPairEstimate] = Field(default_factory=list)
    reasons: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
