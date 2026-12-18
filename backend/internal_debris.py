"""Synthetic 2D travel-time tomography for an internal debris grid.

This is a deterministic demonstration model, not a physical assessment tool.
"""

from itertools import combinations
from math import hypot

import networkx as nx
import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.linalg import lsqr

GRID_SIZE = 8
CELL_SIZE_M = 1.0
_BACKGROUND_VELOCITY_MPS = 2500.0
_POCKET_VELOCITY_MPS = 800.0
_NOISE_STD_SECONDS = 2e-6
_RANDOM_SEED = 42


def _ground_truth_velocity_grid() -> np.ndarray:
    """Create the private synthetic truth used only for data and evaluation."""
    velocities = np.full(
        (GRID_SIZE, GRID_SIZE),
        _BACKGROUND_VELOCITY_MPS,
        dtype=float,
    )
    velocities[3:5, 3:5] = _POCKET_VELOCITY_MPS
    return velocities


def _perimeter_sensors() -> list[tuple[str, tuple[float, float]]]:
    """Place six sensors along each side of the square grid."""
    offsets = np.linspace(
        CELL_SIZE_M / 2,
        GRID_SIZE * CELL_SIZE_M - CELL_SIZE_M / 2,
        6,
    )
    sensors: list[tuple[str, tuple[float, float]]] = []
    for side, offset in (
        ("top", lambda value: (value, 0.0)),
        ("right", lambda value: (GRID_SIZE * CELL_SIZE_M, value)),
        ("bottom", lambda value: (value, GRID_SIZE * CELL_SIZE_M)),
        ("left", lambda value: (0.0, value)),
    ):
        sensors.extend((side, offset(float(position))) for position in offsets)
    return sensors


def _ray_cell_lengths(
    start: tuple[float, float],
    end: tuple[float, float],
) -> np.ndarray:
    """Return each grid cell's length along a segment using grid crossings."""
    x0, y0 = start
    x1, y1 = end
    dx = x1 - x0
    dy = y1 - y0
    segment_length = hypot(dx, dy)
    crossings = [0.0, 1.0]

    if dx != 0.0:
        for boundary_index in range(GRID_SIZE + 1):
            boundary_x = boundary_index * CELL_SIZE_M
            fraction = (boundary_x - x0) / dx
            if 0.0 < fraction < 1.0:
                crossings.append(fraction)
    if dy != 0.0:
        for boundary_index in range(GRID_SIZE + 1):
            boundary_y = boundary_index * CELL_SIZE_M
            fraction = (boundary_y - y0) / dy
            if 0.0 < fraction < 1.0:
                crossings.append(fraction)

    ordered = np.sort(np.asarray(crossings, dtype=float))
    unique = [float(ordered[0])]
    for fraction in ordered[1:]:
        if fraction - unique[-1] > 1e-12:
            unique.append(float(fraction))

    lengths = np.zeros(GRID_SIZE * GRID_SIZE, dtype=float)
    for lower, upper in zip(unique, unique[1:]):
        midpoint = (lower + upper) / 2.0
        x_mid = x0 + midpoint * dx
        y_mid = y0 + midpoint * dy
        col = int(np.floor(x_mid / CELL_SIZE_M))
        row = int(np.floor(y_mid / CELL_SIZE_M))
        col = min(max(col, 0), GRID_SIZE - 1)
        row = min(max(row, 0), GRID_SIZE - 1)
        flat_index = row * GRID_SIZE + col
        lengths[flat_index] += segment_length * (upper - lower)

    return lengths


def _build_ray_matrix() -> csr_matrix:
    """Build rays joining every pair of sensors on different grid sides."""
    sensors = _perimeter_sensors()
    ray_lengths = [
        _ray_cell_lengths(start[1], end[1])
        for start, end in combinations(sensors, 2)
        if start[0] != end[0]
    ]
    return csr_matrix(np.asarray(ray_lengths, dtype=float))


def _invert_ray_data(ray_matrix: csr_matrix, travel_times_seconds: np.ndarray) -> np.ndarray:
    """Estimate cell slowness from ray lengths and times only."""
    # Work in milliseconds and milliseconds-per-metre so damp=0.2 is mild
    # relative to the typical slowness values instead of dominating seconds.
    result = lsqr(
        ray_matrix,
        travel_times_seconds * 1000.0,
        damp=0.2,
    )
    return np.asarray(result[0], dtype=float) / 1000.0


def _find_route(detected_void_cells: set[tuple[int, int]]) -> dict:
    """Find a four-neighbour route that does not enter detected void cells."""
    start = (0, 0)
    goal = (GRID_SIZE - 1, GRID_SIZE - 1)
    available = {
        (row, col)
        for row in range(GRID_SIZE)
        for col in range(GRID_SIZE)
        if (row, col) not in detected_void_cells
    }

    graph = nx.grid_2d_graph(GRID_SIZE, GRID_SIZE)
    graph.remove_nodes_from(set(graph.nodes) - available)
    try:
        path = nx.astar_path(
            graph,
            start,
            goal,
            heuristic=lambda node, target: abs(node[0] - target[0])
            + abs(node[1] - target[1]),
        )
    except (nx.NetworkXNoPath, nx.NodeNotFound):
        return {"found": False, "path": []}

    return {
        "found": True,
        "path": [[int(row), int(col)] for row, col in path],
    }


def run_synthetic_tomography(threshold_mps: float = 1600.0) -> dict:
    """Generate synthetic cross-grid travel times and invert them into a map."""
    threshold = float(threshold_mps)
    if not np.isfinite(threshold) or threshold <= 0.0:
        raise ValueError("threshold_mps must be a finite positive number.")

    ground_truth_velocity = _ground_truth_velocity_grid()
    true_slowness = 1.0 / ground_truth_velocity.reshape(-1)
    ray_matrix = _build_ray_matrix()

    rng = np.random.default_rng(_RANDOM_SEED)
    travel_times_seconds = np.asarray(ray_matrix @ true_slowness).reshape(-1)
    travel_times_seconds += rng.normal(
        loc=0.0,
        scale=_NOISE_STD_SECONDS,
        size=travel_times_seconds.shape,
    )

    estimated_slowness = _invert_ray_data(ray_matrix, travel_times_seconds)
    safe_slowness = np.maximum(estimated_slowness, 1.0 / 3500.0)
    estimated_velocity = np.clip(
        1.0 / safe_slowness,
        500.0,
        3500.0,
    ).reshape(GRID_SIZE, GRID_SIZE)

    truth_void_mask = ground_truth_velocity < threshold
    estimated_void_mask = estimated_velocity < threshold
    intersection = int(np.count_nonzero(truth_void_mask & estimated_void_mask))
    union = int(np.count_nonzero(truth_void_mask | estimated_void_mask))
    void_iou = intersection / union if union else 1.0

    detected_void_cells = [
        [int(row), int(col)]
        for row, col in np.argwhere(estimated_void_mask)
    ]

    return {
        "model_tag": "SYNTHETIC TOMOGRAPHY MODEL",
        "grid_size": GRID_SIZE,
        "ray_count": int(ray_matrix.shape[0]),
        "threshold_mps": threshold,
        "estimated_velocity_mps": estimated_velocity.tolist(),
        "detected_void_cells": detected_void_cells,
        "evaluation": {
            "mean_abs_error_mps": float(
                np.mean(np.abs(estimated_velocity - ground_truth_velocity))
            ),
            "void_iou": float(void_iou),
            "ground_truth_hidden_from_solver": True,
        },
        "route": _find_route(
            {tuple(cell) for cell in detected_void_cells}
        ),
    }


if __name__ == "__main__":
    summary = run_synthetic_tomography()
    print("Synthetic tomography summary")
    print(f"Ray count: {summary['ray_count']}")
    print(
        "Mean absolute error (m/s): "
        f"{summary['evaluation']['mean_abs_error_mps']:.2f}"
    )
    print(f"Void IoU: {summary['evaluation']['void_iou']:.3f}")
    print(f"Detected void cells: {len(summary['detected_void_cells'])}")
    print(f"Route found: {summary['route']['found']}")
