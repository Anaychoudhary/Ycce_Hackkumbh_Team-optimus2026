"""Phase 3 signal loading and preprocessing for SUB-SURFACE.

Loads per-sensor CSV waveforms and observable metadata (`metadata.json`) from a
scenario directory, applies mean removal (demeaning) and optional zero-phase
SciPy Butterworth band-pass filtering, and preserves sensor IDs, sampling
frequencies, and 3D coordinates.

IMPORTANT: Never loads `ground_truth.json`.
"""

import csv
import json
from pathlib import Path
import numpy as np
from pydantic import BaseModel, ConfigDict, ValidationError
from scipy import signal as scipy_signal

try:
    from .signal_models import ScenarioMetadata, SensorWaveform
except ImportError:
    from signal_models import ScenarioMetadata, SensorWaveform


class SignalProcessingError(ValueError):
    """Raised when signal files or preprocessing parameters are invalid."""


class LoadedScenarioData(BaseModel):
    """Container for loaded observable metadata and per-sensor waveforms."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    metadata: ScenarioMetadata
    waveforms: list[SensorWaveform]


def _load_single_sensor_csv(csv_path: Path) -> tuple[np.ndarray, np.ndarray]:
    """Load `time_s` and `amplitude` columns from one sensor CSV file."""
    if not csv_path.is_file():
        raise FileNotFoundError(f"Missing sensor waveform CSV file: {csv_path}")

    times: list[float] = []
    amplitudes: list[float] = []

    with csv_path.open("r", newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None or not {"time_s", "amplitude"}.issubset(
            set(reader.fieldnames)
        ):
            raise SignalProcessingError(
                f"Invalid CSV header in {csv_path.name}; expected 'time_s' and 'amplitude'."
            )

        for row_num, row in enumerate(reader, start=2):
            try:
                t_val = float(row["time_s"])
                a_val = float(row["amplitude"])
            except (TypeError, ValueError) as exc:
                raise SignalProcessingError(
                    f"Non-numeric value in {csv_path.name} at row {row_num}."
                ) from exc
            times.append(t_val)
            amplitudes.append(a_val)

    if not times:
        raise SignalProcessingError(f"Sensor CSV file is empty: {csv_path.name}")

    time_arr = np.asarray(times, dtype=np.float64)
    amp_arr = np.asarray(amplitudes, dtype=np.float64)

    if not (np.all(np.isfinite(time_arr)) and np.all(np.isfinite(amp_arr))):
        raise SignalProcessingError(
            f"Non-finite (NaN/Inf) values found in {csv_path.name}."
        )

    return time_arr, amp_arr


def load_scenario_signals(scenario_dir: Path | str) -> LoadedScenarioData:
    """Load observable metadata and sensor CSV waveforms from a scenario folder.

    Ground-truth files (`ground_truth.json`) are intentionally never read here.
    """
    target_dir = Path(scenario_dir)
    if not target_dir.is_dir():
        raise FileNotFoundError(f"Scenario directory not found: {target_dir}")

    metadata_path = target_dir / "metadata.json"
    if not metadata_path.is_file():
        raise FileNotFoundError(f"Missing metadata.json in scenario directory: {target_dir}")

    try:
        raw_metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        metadata = ScenarioMetadata.model_validate(raw_metadata)
    except (json.JSONDecodeError, ValidationError) as exc:
        raise SignalProcessingError(f"Invalid metadata.json in {target_dir}: {exc}") from exc

    if not metadata.sensor_locations:
        raise SignalProcessingError("metadata.json contains no sensor_locations.")

    waveforms: list[SensorWaveform] = []
    expected_length: int | None = None

    for idx, sensor in enumerate(metadata.sensor_locations):
        filename = (
            metadata.waveform_files[idx]
            if idx < len(metadata.waveform_files)
            else f"{sensor.sensor_id}.csv"
        )
        csv_path = target_dir / filename
        time_arr, amp_arr = _load_single_sensor_csv(csv_path)

        if expected_length is None:
            expected_length = len(time_arr)
        elif len(time_arr) != expected_length:
            raise SignalProcessingError(
                f"Length mismatch in {filename}: expected {expected_length} samples, got {len(time_arr)}."
            )

        waveforms.append(
            SensorWaveform(
                sensor_id=sensor.sensor_id,
                coordinates=sensor.coordinates,
                sampling_frequency_hz=metadata.sampling_frequency_hz,
                time_s=time_arr,
                amplitude=amp_arr,
            )
        )

    return LoadedScenarioData(metadata=metadata, waveforms=waveforms)


def remove_mean(amplitude: np.ndarray) -> np.ndarray:
    """Remove DC offset (mean) from a 1D signal array."""
    arr = np.asarray(amplitude, dtype=np.float64)
    if arr.size == 0:
        raise SignalProcessingError("Cannot demean an empty signal array.")
    return arr - float(np.mean(arr))


def bandpass_filter(
    amplitude: np.ndarray,
    sampling_frequency_hz: float,
    low_hz: float = 70.0,
    high_hz: float = 220.0,
    order: int = 4,
) -> np.ndarray:
    """Apply a zero-phase Butterworth band-pass filter using SciPy.

    Zero-phase filtering (`sosfiltfilt`) preserves arrival-time alignment across
    channels, which is essential for accurate TDOA estimation.
    """
    arr = np.asarray(amplitude, dtype=np.float64)
    nyquist = 0.5 * sampling_frequency_hz
    if not (0.0 < low_hz < high_hz < nyquist):
        raise SignalProcessingError(
            f"Invalid band-pass cutoffs [{low_hz}, {high_hz}] Hz for Nyquist {nyquist} Hz."
        )
    if arr.size < 18:
        raise SignalProcessingError(
            "Signal is too short for zero-phase Butterworth band-pass filtering."
        )

    sos = scipy_signal.butter(
        order,
        [low_hz, high_hz],
        btype="bandpass",
        fs=sampling_frequency_hz,
        output="sos",
    )
    return scipy_signal.sosfiltfilt(sos, arr)


def preprocess_waveforms(
    waveforms: list[SensorWaveform],
    demean: bool = True,
    apply_bandpass: bool = True,
    low_hz: float = 70.0,
    high_hz: float = 220.0,
    filter_order: int = 4,
) -> list[SensorWaveform]:
    """Preprocess each sensor waveform while preserving IDs, rate, and coordinates."""
    if not waveforms:
        raise SignalProcessingError("Cannot preprocess an empty list of waveforms.")

    processed: list[SensorWaveform] = []
    for wf in waveforms:
        values = np.asarray(wf.amplitude, dtype=np.float64).copy()
        if demean:
            values = remove_mean(values)
        if apply_bandpass:
            values = bandpass_filter(
                values,
                sampling_frequency_hz=wf.sampling_frequency_hz,
                low_hz=low_hz,
                high_hz=high_hz,
                order=filter_order,
            )

        processed.append(
            SensorWaveform(
                sensor_id=wf.sensor_id,
                coordinates=wf.coordinates,
                sampling_frequency_hz=wf.sampling_frequency_hz,
                time_s=wf.time_s.copy(),
                amplitude=values,
            )
        )

    return processed
