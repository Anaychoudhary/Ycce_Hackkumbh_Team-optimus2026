"""Basic automated tests for the SUB-SURFACE backend endpoints.

Checks:
- GET /api/health
- POST /api/analyze
- POST /api/simulate-removal
- POST /api/shoring
- POST /api/route
- Basic validation/error handling and CORS configuration
"""

from fastapi.testclient import TestClient

try:
    from .main import app
except ImportError:
    from main import app

client = TestClient(app)


def test_health_endpoint() -> None:
    """Verify GET /api/health returns online status and project metadata."""
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "online",
        "project": "SUB-SURFACE",
        "version": "0.1.0",
    }


def test_analyze_endpoint() -> None:
    """Verify POST /api/analyze returns the expected mock survivor data."""
    response = client.post("/api/analyze", json={})
    assert response.status_code == 200
    assert response.json() == {
        "detected": True,
        "position_m": {"x": 4.2, "y": 3.1, "z": 2.0},
        "confidence": 0.82,
        "status": "SURVIVOR_POSSIBLE",
    }


def test_simulate_removal_endpoint() -> None:
    """Verify POST /api/simulate-removal returns the expected mock displacement data."""
    response = client.post("/api/simulate-removal", json={"block_id": "B03"})
    assert response.status_code == 200
    assert response.json() == {
        "block_id": "B03",
        "max_displacement_m": 0.067,
        "threshold_m": 0.05,
        "unstable": True,
    }


def test_shoring_endpoint() -> None:
    """Verify POST /api/shoring returns the expected mock factor-of-safety data."""
    response = client.post("/api/shoring", json={})
    assert response.status_code == 200
    assert response.json() == {
        "factor_of_safety": 2.1,
        "target_factor_of_safety": 2.0,
        "passes": True,
    }


def test_route_endpoint() -> None:
    """Verify POST /api/route returns the expected mock rescue path."""
    response = client.post("/api/route", json={})
    assert response.status_code == 200
    assert response.json() == {
        "found": True,
        "distance_m": 8.5,
        "risk": "AMBER",
        "path": [
            {"x": 0, "y": 0, "z": 0},
            {"x": 2, "y": 1, "z": 0},
            {"x": 5, "y": 4, "z": 0},
        ],
    }


def test_validation_and_custom_error_handling() -> None:
    """Verify invalid requests return structured JSON error responses."""
    # Pydantic validation error (signal_strength > 1.0)
    invalid_response = client.post("/api/analyze", json={"signal_strength": 1.5})
    assert invalid_response.status_code == 422
    body = invalid_response.json()
    assert body["error"] == "Invalid request payload"
    assert isinstance(body["detail"], list)

    # Whitespace-only block_id triggers HTTP 400 error handler
    blank_block_response = client.post("/api/simulate-removal", json={"block_id": "   "})
    assert blank_block_response.status_code == 400
    assert blank_block_response.json() == {
        "error": "Request failed",
        "detail": "block_id must not be blank.",
    }


def test_cors_allows_react_dev_server() -> None:
    """Verify CORS allows requests from http://localhost:5173 and http://127.0.0.1:5173."""
    for origin in ("http://localhost:5173", "http://127.0.0.1:5173"):
        response = client.get(
            "/api/health",
            headers={"Origin": origin},
        )
        assert response.status_code == 200
        assert response.headers.get("access-control-allow-origin") == origin

        preflight = client.options(
            "/api/health",
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": "GET",
            },
        )
        assert preflight.status_code == 200
        assert preflight.headers.get("access-control-allow-origin") == origin


def test_post_endpoints_accept_empty_body() -> None:
    """Verify POST endpoints work even when called without a JSON body."""
    for path in (
        "/api/analyze",
        "/api/simulate-removal",
        "/api/shoring",
        "/api/route",
    ):
        response = client.post(path)
        assert response.status_code == 200

