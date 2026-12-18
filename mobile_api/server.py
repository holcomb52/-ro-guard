"""FastAPI server for Ops Command mobile — deploy for TestFlight / phone access."""

import os
from typing import Optional

from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from jarvis.diagnostic_pods_snapshot import diagnostic_pods_http_payload
from mobile_api.snapshot_builder import build_mobile_snapshot

API_KEY = os.getenv("MOBILE_API_KEY", "").strip()
ALLOWED_ORIGINS = os.getenv("MOBILE_API_CORS", "*").split(",")

app = FastAPI(title="Ops Command API", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET"],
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


@app.get("/v1/pods")
def diagnostic_pods(x_api_key: Optional[str] = Header(default=None, alias="X-API-Key")):
    """Read-only diagnostic pod board. Same API key as /v1/snapshot. Not payroll-gated."""
    _check_key(x_api_key)
    status, payload = diagnostic_pods_http_payload()
    if status != 200:
        return JSONResponse(status_code=status, content=payload)
    return payload
