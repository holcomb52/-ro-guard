"""stdlib HTTP server for Ops Command mobile — no FastAPI (Python 3.9 friendly)."""

from __future__ import annotations

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Optional
from urllib.parse import parse_qs, unquote, urlparse

from mobile_api.snapshot_builder import build_mobile_snapshot
from jarvis.diagnostic_pods_snapshot import diagnostic_pods_http_payload, lookup_diagnostic_pod_http
from jarvis.diagnostic_pods_write import (
    match_diagnostic_pods_write,
    perform_diagnostic_pods_write,
)
from jarvis.payroll_snapshot import build_payroll_mobile_snapshot
from jarvis.tool_room_snapshot import (
    build_tool_room_mobile_snapshot,
    perform_tool_checkin,
    perform_tool_checkout,
    search_tool_room_catalog,
)

API_KEY = os.getenv("MOBILE_API_KEY", "").strip()
PAYROLL_VIEWER_KEY = os.getenv("MOBILE_PAYROLL_VIEWER_KEY", "").strip()
PORT = int(os.getenv("PORT") or os.getenv("MOBILE_API_PORT") or "8780")
_ALLOW_METHODS = "GET, POST, PUT, OPTIONS"


class MobileAPIHandler(BaseHTTPRequestHandler):
    server_version = "OpsCommandAPI/1.0"

    def log_message(self, fmt: str, *args) -> None:
        print(f"[mobile-api] {self.address_string()} {fmt % args}")

    def _send_json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload, default=str).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-API-Key, X-Payroll-Key")
        self.send_header("Access-Control-Allow-Methods", _ALLOW_METHODS)
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            return {}
        return data if isinstance(data, dict) else {}

    def _read_json_object(self) -> tuple[dict[str, Any] | None, dict[str, str] | None]:
        """Return (object, None) or (None, error body). Invalid JSON is not an empty object."""
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}, None
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            return None, {
                "error": "invalid_json",
                "detail": "Request body must be a JSON object.",
            }
        if not isinstance(data, dict):
            return None, {
                "error": "invalid_json",
                "detail": "Request body must be a JSON object.",
            }
        return data, None

    def _handle_pod_write(self, method: str, path: str) -> bool:
        if match_diagnostic_pods_write(method, path) is None:
            return False
        if self._check_key() == "denied":
            return True
        body, error = self._read_json_object()
        if error is not None:
            self._send_json(400, error)
            return True
        try:
            result = perform_diagnostic_pods_write(method, path, body or {})
        except Exception as exc:
            self._send_json(500, {"detail": str(exc)})
            return True
        if result is None:
            self._send_json(404, {"detail": "Not found"})
            return True
        status, payload = result
        self._send_json(status, payload)
        return True

    def _check_key(self) -> Optional[str]:
        if not API_KEY:
            return None
        key = (self.headers.get("X-API-Key") or "").strip()
        if key != API_KEY:
            self._send_json(401, {"detail": "Invalid API key"})
            return "denied"
        return None

    def _check_payroll_key(self) -> Optional[str]:
        if not PAYROLL_VIEWER_KEY:
            self._send_json(503, {"detail": "Payroll viewer access is not configured on the API."})
            return "denied"
        key = (self.headers.get("X-Payroll-Key") or "").strip()
        if key != PAYROLL_VIEWER_KEY:
            self._send_json(403, {"detail": "Payroll access denied"})
            return "denied"
        return None

    def do_OPTIONS(self) -> None:
        self._send_json(200, {"ok": True})

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/health":
            self._send_json(200, {"status": "ok"})
            return
        if path == "/v1/snapshot":
            if self._check_key() == "denied":
                return
            try:
                query = parse_qs(urlparse(self.path).query)
                payload = build_mobile_snapshot(
                    ro_from=(query.get("ro_from") or [None])[0],
                    ro_to=(query.get("ro_to") or [None])[0],
                    recall_from=(query.get("recall_from") or [None])[0],
                    recall_to=(query.get("recall_to") or [None])[0],
                    maint_from=(query.get("maint_from") or [None])[0],
                    maint_to=(query.get("maint_to") or [None])[0],
                    fyi_from=(query.get("fyi_from") or [None])[0],
                    fyi_to=(query.get("fyi_to") or [None])[0],
                    popps_month=(query.get("popps_month") or [None])[0],
                )
                self._send_json(200, payload)
            except Exception as exc:
                self._send_json(500, {"detail": str(exc)})
            return
        if path == "/v1/pods":
            if self._check_key() == "denied":
                return
            try:
                status, payload = diagnostic_pods_http_payload()
                self._send_json(status, payload)
            except Exception as exc:
                self._send_json(500, {"detail": str(exc)})
            return
        lookup_serial = _diagnostic_pod_lookup_serial(self.path)
        if lookup_serial is not None:
            if self._check_key() == "denied":
                return
            try:
                status, payload = lookup_diagnostic_pod_http(lookup_serial)
                self._send_json(status, payload)
            except Exception as exc:
                self._send_json(500, {"detail": str(exc)})
            return
        if path == "/v1/payroll":
            if self._check_key() == "denied":
                return
            if self._check_payroll_key() == "denied":
                return
            try:
                query = parse_qs(urlparse(self.path).query)
                payload = build_payroll_mobile_snapshot(
                    pay_period=(query.get("pay_period") or [None])[0],
                )
                self._send_json(200, payload)
            except Exception as exc:
                self._send_json(500, {"detail": str(exc)})
            return
        if path == "/v1/tool-room":
            if self._check_key() == "denied":
                return
            try:
                self._send_json(200, build_tool_room_mobile_snapshot())
            except Exception as exc:
                self._send_json(500, {"detail": str(exc)})
            return
        if path == "/v1/tool-room/search":
            if self._check_key() == "denied":
                return
            try:
                query = parse_qs(urlparse(self.path).query)
                q = (query.get("q") or [""])[0] or ""
                limit_raw = (query.get("limit") or ["40"])[0]
                try:
                    limit = max(1, min(100, int(limit_raw)))
                except ValueError:
                    limit = 40
                self._send_json(200, search_tool_room_catalog(q, limit=limit))
            except Exception as exc:
                self._send_json(500, {"detail": str(exc)})
            return
        self._send_json(404, {"detail": "Not found"})

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        if self._handle_pod_write("POST", path):
            return
        if path == "/v1/tool-room/checkout":
            if self._check_key() == "denied":
                return
            body = self._read_json()
            try:
                result = perform_tool_checkout(
                    tool_id=str(body.get("tool_id") or "").strip(),
                    tech_name=str(body.get("tech_name") or "").strip(),
                    ro_number=str(body.get("ro_number") or "").strip(),
                    qty=int(body.get("qty") or 1),
                    note=str(body.get("note") or "").strip(),
                )
                self._send_json(200 if result.get("ok") else 400, result)
            except Exception as exc:
                self._send_json(500, {"ok": False, "message": str(exc)})
            return
        if path == "/v1/tool-room/checkin":
            if self._check_key() == "denied":
                return
            body = self._read_json()
            try:
                result = perform_tool_checkin(
                    checkout_id=str(body.get("checkout_id") or "").strip(),
                    note=str(body.get("note") or "").strip(),
                )
                self._send_json(200 if result.get("ok") else 400, result)
            except Exception as exc:
                self._send_json(500, {"ok": False, "message": str(exc)})
            return
        self._send_json(404, {"detail": "Not found"})

    def do_PUT(self) -> None:
        path = urlparse(self.path).path
        if self._handle_pod_write("PUT", path):
            return
        self._send_json(404, {"detail": "Not found"})


def _diagnostic_pod_lookup_serial(path: str) -> str | None:
    """Serial for GET /v1/pods/lookup, or None when this request is not that route."""
    parsed = urlparse(path)
    parts = [unquote(part) for part in parsed.path.strip("/").split("/") if part]
    if parts == ["v1", "pods", "lookup"]:
        return (parse_qs(parsed.query).get("serial") or [""])[0]
    if len(parts) == 4 and parts[0] == "v1" and parts[1] == "pods" and parts[2] == "lookup":
        return parts[3]
    return None


def main() -> None:
    host = "0.0.0.0"
    server = ThreadingHTTPServer((host, PORT), MobileAPIHandler)
    print(f"Ops Command API listening on 0.0.0.0:{PORT}")
    print(f"  health:    /health")
    print(f"  snapshot:  /v1/snapshot")
    print(f"  pods:      /v1/pods")
    print(f"  pod lookup: GET /v1/pods/lookup?serial=")
    print(f"  pod writes: POST /v1/pods, POST /v1/pods/people,")
    print(f"             PUT /v1/pods/{{id}}/assignments,")
    print(f"             PUT /v1/pods/people/{{id}}/assignments")
    print(f"  tool-room: /v1/tool-room")
    if not API_KEY:
        print("Warning: MOBILE_API_KEY not set — API is open on this network.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Stopped.")


if __name__ == "__main__":
    main()
