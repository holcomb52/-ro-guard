"""FastAPI server for Ops Command mobile — deploy for TestFlight / phone access."""

from __future__ import annotations

import json
import os
from typing import Optional

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from jarvis.diagnostic_pods_snapshot import diagnostic_pods_http_payload, lookup_diagnostic_pod_http
from jarvis.diagnostic_pods_write import perform_diagnostic_pods_write
from mobile_api.snapshot_builder import build_mobile_snapshot

API_KEY = os.getenv("MOBILE_API_KEY", "").strip()
ALLOWED_ORIGINS = os.getenv("MOBILE_API_CORS", "*").split(",")

app = FastAPI(title="Ops Command API", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "OPTIONS"],
    allow_headers=["*"],
)


def _check_key(header_key: Optional[str]) -> None:
    if not API_KEY:
        return
    if (header_key or "").strip() != API_KEY:
        raise HTTPException(status_code=401, detail="Invalid API key")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/v1/snapshot")
def snapshot(x_api_key: Optional[str] = Header(default=None, alias="X-API-Key")) -> dict:
    _check_key(x_api_key)
    return build_mobile_snapshot()


@app.get("/v1/pods/lookup")
def lookup_diagnostic_pod_query(
    serial: str = "",
    x_api_key: Optional[str] = Header(default=None, alias="X-API-Key"),
) -> JSONResponse:
    """Find a pod by MDP / serial number. Same API key as GET /v1/pods."""
    _check_key(x_api_key)
    status, payload = lookup_diagnostic_pod_http(serial)
    return JSONResponse(status_code=status, content=payload)


@app.get("/v1/pods/lookup/{serial}")
def lookup_diagnostic_pod_path(
    serial: str,
    x_api_key: Optional[str] = Header(default=None, alias="X-API-Key"),
) -> JSONResponse:
    """Find a pod by MDP / serial number. Same API key as GET /v1/pods."""
    _check_key(x_api_key)
    status, payload = lookup_diagnostic_pod_http(serial)
    return JSONResponse(status_code=status, content=payload)


@app.get("/v1/pods")
def diagnostic_pods(x_api_key: Optional[str] = Header(default=None, alias="X-API-Key")):
    """Diagnostic pod board. Same API key as /v1/snapshot. Not payroll-gated."""
    _check_key(x_api_key)
    status, payload = diagnostic_pods_http_payload()
    if status != 200:
        return JSONResponse(status_code=status, content=payload)
    return payload


def _json_object(raw: bytes) -> tuple[dict | None, JSONResponse | None]:
    if not raw.strip():
        return {}, None
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        data = None
    if not isinstance(data, dict):
        return None, JSONResponse(
            status_code=400,
            content={"error": "invalid_json", "detail": "Request body must be a JSON object."},
        )
    return data, None


async def _pod_write(request: Request, x_api_key: Optional[str]) -> JSONResponse:
    _check_key(x_api_key)
    body, error = _json_object(await request.body())
    if error is not None:
        return error
    try:
        result = perform_diagnostic_pods_write(request.method, request.url.path, body or {})
    except Exception as exc:
        return JSONResponse(status_code=500, content={"detail": str(exc)})
    if result is None:
        return JSONResponse(status_code=404, content={"detail": "Not found"})
    status, payload = result
    return JSONResponse(status_code=status, content=payload)


@app.post("/v1/pods")
async def create_diagnostic_pod(
    request: Request,
    x_api_key: Optional[str] = Header(default=None, alias="X-API-Key"),
) -> JSONResponse:
    """Add a diagnostic pod. Same API key as GET /v1/pods."""
    return await _pod_write(request, x_api_key)


@app.post("/v1/pods/people")
async def create_diagnostic_pod_person(
    request: Request,
    x_api_key: Optional[str] = Header(default=None, alias="X-API-Key"),
) -> JSONResponse:
    """Add a technician or service advisor. Same API key as GET /v1/pods."""
    return await _pod_write(request, x_api_key)


@app.put("/v1/pods/people/{person_id}/assignments")
async def replace_person_pod_assignments(
    request: Request,
    x_api_key: Optional[str] = Header(default=None, alias="X-API-Key"),
) -> JSONResponse:
    """Replace the pods assigned to one person. Same API key as GET /v1/pods."""
    return await _pod_write(request, x_api_key)


@app.put("/v1/pods/{pod_id}/assignments")
async def replace_pod_assignments(
    request: Request,
    x_api_key: Optional[str] = Header(default=None, alias="X-API-Key"),
) -> JSONResponse:
    """Replace the people assigned to one pod. Same API key as GET /v1/pods."""
    return await _pod_write(request, x_api_key)
