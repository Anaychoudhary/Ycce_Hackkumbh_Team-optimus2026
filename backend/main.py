"""Entry point for the SUB-SURFACE FastAPI backend.

Configures:
- FastAPI application metadata
- CORS middleware for the React development server at http://localhost:5173
- Global JSON error handlers for predictable error responses
- API routes under /api/*
"""

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

try:
    from .routes import router as api_router
except ImportError:
    from routes import router as api_router

try:
    from .internal_debris import run_synthetic_tomography
except ImportError:
    from internal_debris import run_synthetic_tomography

app = FastAPI(
    title="SUB-SURFACE Backend",
    description="Hackathon backend foundation for the SUB-SURFACE project (mock endpoints).",
    version="0.1.0",
)

# Allow requests from the React Vite dev server (localhost and 127.0.0.1).
ALLOWED_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    """Return clean JSON when an HTTPException is raised."""
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": "Request failed",
            "detail": exc.detail,
        },
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    """Return clean JSON when request body validation fails."""
    return JSONResponse(
        status_code=422,
        content={
            "error": "Invalid request payload",
            "detail": exc.errors(),
        },
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Catch unexpected server errors and always respond with valid JSON."""
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "error": "Internal server error",
            "detail": str(exc),
        },
    )


app.include_router(api_router)


@app.get("/api/internal-scan")
async def internal_scan(threshold_mps: float = 1600.0):
    return run_synthetic_tomography(threshold_mps=threshold_mps)
