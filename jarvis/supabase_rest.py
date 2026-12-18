"""Direct PostgREST reads for JARVIS — macOS curl only (no httpx/proxy)."""

from __future__ import annotations

import json
import re
import subprocess
import tempfile
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any


def normalize_supabase_url(url: str) -> str:
    """Strip quotes/paths and keep only https://<ref>.supabase.co."""
    text = (url or "").strip().strip('"').strip("'").strip()
    if not text:
        return ""
    match = re.search(r"https?://([a-z0-9]+)\.supabase\.co", text, flags=re.IGNORECASE)
    if match:
        return f"https://{match.group(1).lower()}.supabase.co"
    # Catch pasted URLs that include illegal host characters (e.g. &)
    if "supabase.co" in text.lower() and not re.search(
        r"https?://[a-z0-9]+\.supabase\.co", text, flags=re.IGNORECASE
    ):
        raise RuntimeError(
            "FIXED_OPS_SUPABASE_URL looks invalid (host must be letters/numbers only). "
            "In Supabase → Settings → Data API, copy Project URL exactly."
        )
    return text.rstrip("/")

def _parse_content_range(value: str) -> int | None:
    if not value or "/" not in value:
        return None
    total = value.rsplit("/", 1)[-1].strip()
    if total == "*":
        return None
    try:
        return int(total)
    except ValueError:
        return None


def _parse_json_rows(body: str) -> list[dict]:
    text = body.strip().lstrip("\ufeff")
    if not text:
        return []

    rows: list[dict] = []
    decoder = json.JSONDecoder()
    idx = 0
    while idx < len(text):
        while idx < len(text) and text[idx].isspace():
            idx += 1
        if idx >= len(text):
            break
        try:
            data, end = decoder.raw_decode(text, idx)
        except json.JSONDecodeError:
            if rows:
                break
            raise
        if isinstance(data, list):
            rows.extend(item for item in data if isinstance(item, dict))
        elif isinstance(data, dict):
            if data.get("message"):
                code = data.get("code") or "error"
                raise RuntimeError(f"{code}: {data.get('message')}")
            rows.append(data)
        idx = end
    return rows


def _curl_get(url: str, headers: dict[str, str]) -> tuple[list[dict], int | None]:
    body_path = "/tmp/jarvis-supabase-body.json"
    cmd = [
        "/usr/bin/curl",
        "-sS",
        "--max-time",
        "90",
        "--noproxy",
        "*",
        "-D",
        "/tmp/jarvis-supabase-headers.txt",
        "-o",
        body_path,
    ]
    for key, value in headers.items():
        cmd.extend(["-H", f"{key}: {value}"])
    cmd.append(url)
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()
        raise RuntimeError(err or f"curl exit {proc.returncode}")
    total = None
    header_file = Path("/tmp/jarvis-supabase-headers.txt")
    if header_file.is_file():
        for line in header_file.read_text(encoding="utf-8").splitlines():
            if line.lower().startswith("content-range:"):
                total = _parse_content_range(line.split(":", 1)[-1].strip())
                break
    body = Path(body_path).read_text(encoding="utf-8")
    if body.lstrip().startswith("{") and '"message"' in body:
        try:
            payload = json.loads(body)
            if isinstance(payload, dict) and payload.get("message"):
                code = payload.get("code") or "error"
                raise RuntimeError(f"{code}: {payload.get('message')}")
        except json.JSONDecodeError:
            pass
    return _parse_json_rows(body), total


def _curl_mutate(
    method: str,
    url: str,
    headers: dict[str, str],
    payload: Any,
) -> list[dict]:
    """POST / PATCH / PUT / DELETE via curl (same proxy-safe path as reads).

    Body is written to a temp file and passed with ``-d @file`` so large
    jsonb payloads (e.g. Specialty Tool Room inventory) do not hit
    ``[Errno 7] Argument list too long``. DELETE sends no body.
    """
    response_path = Path("/tmp/jarvis-supabase-mutate-body.json")
    payload_path: Path | None = None
    if payload is not None:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            suffix=".json",
            prefix="jarvis-supabase-payload-",
            delete=False,
        ) as handle:
            json.dump(payload, handle, default=str)
            payload_path = Path(handle.name)

    cmd = [
        "/usr/bin/curl",
        "-sS",
        "--max-time",
        "120",
        "--noproxy",
        "*",
        "-X",
        method.upper(),
        "-o",
        str(response_path),
        "-w",
        "%{http_code}",
    ]
    for key, value in headers.items():
        cmd.extend(["-H", f"{key}: {value}"])
    # @file keeps ARG_MAX safe for ~1MB+ inventory documents
    if payload_path is not None:
        cmd.extend(["--data-binary", f"@{payload_path}"])
    cmd.append(url)
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    finally:
        if payload_path is not None:
            try:
                payload_path.unlink(missing_ok=True)
            except OSError:
                pass
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()
        raise RuntimeError(err or f"curl exit {proc.returncode}")
    status = (proc.stdout or "").strip()
    body = response_path.read_text(encoding="utf-8") if response_path.is_file() else ""
    if status and status[0] in "45":
        try:
            payload_err = json.loads(body) if body.strip() else {}
        except json.JSONDecodeError:
            payload_err = {}
        if isinstance(payload_err, dict) and payload_err.get("message"):
            code = payload_err.get("code") or status
            raise RuntimeError(f"{code}: {payload_err.get('message')}")
        raise RuntimeError(f"HTTP {status}: {body[:300]}")
    if not body.strip():
        return []
    return _parse_json_rows(body)


def Path_read(path: str) -> str:
    with open(path, encoding="utf-8") as handle:
        return handle.read()


@dataclass
class SupabaseRestClient:
    base_url: str
    api_key: str

    def __post_init__(self) -> None:
        self.base_url = normalize_supabase_url(self.base_url)
        self.api_key = (self.api_key or "").strip().strip('"').strip("'")
        if not self.base_url:
            raise RuntimeError("Supabase URL is empty")

    def table(self, name: str) -> "TableQuery":
        return TableQuery(self, name)

    def _fetch_rows(
        self,
        table: str,
        *,
        columns: str,
        filters: list[tuple[str, str, Any]],
        orders: list[tuple[str, bool]],
        limit: int | None,
        offset: int,
        want_count: bool,
    ) -> tuple[list[dict], int | None]:
        params: list[tuple[str, str]] = [("select", columns)]
        for column, op, value in filters:
            params.append((column, f"{op}.{value}"))
        for column, desc in orders:
            params.append(("order", f"{column}.{'desc' if desc else 'asc'}"))
        query = urllib.parse.urlencode(params)
        url = f"{self.base_url}/rest/v1/{urllib.parse.quote(table)}?{query}"
        headers = {
            "apikey": self.api_key,
            "Authorization": f"Bearer {self.api_key}",
            "Accept": "application/json",
        }
        if want_count:
            headers["Prefer"] = "count=exact"
        if limit is not None:
            end = offset + limit - 1
            headers["Range"] = f"{offset}-{end}"
        return _curl_get(url, headers)


@dataclass
class TableQuery:
    client: SupabaseRestClient
    table: str
    columns: str = "*"
    filters: list[tuple[str, str, Any]] = field(default_factory=list)
    orders: list[tuple[str, bool]] = field(default_factory=list)
    row_limit: int | None = None
    row_offset: int = 0
    want_count: bool = False

    def select(self, columns: str = "*", *, count: str | None = None) -> "TableQuery":
        self.columns = columns
        if count == "exact":
            self.want_count = True
        return self

    def eq(self, column: str, value: Any) -> "TableQuery":
        self.filters.append((column, "eq", value))
        return self

    def order(self, column: str, *, desc: bool = False) -> "TableQuery":
        self.orders.append((column, desc))
        return self

    def limit(self, value: int) -> "TableQuery":
        self.row_limit = value
        return self

    def range(self, start: int, end: int) -> "TableQuery":
        self.row_offset = start
        self.row_limit = end - start + 1
        return self

    def execute(self) -> SimpleNamespace:
        rows, total = self.client._fetch_rows(
            self.table,
            columns=self.columns,
            filters=self.filters,
            orders=self.orders,
            limit=self.row_limit,
            offset=self.row_offset,
            want_count=self.want_count,
        )
        return SimpleNamespace(data=rows, count=total)

    def insert(self, row: dict[str, Any]) -> "TableMutation":
        return TableMutation(self.client, self.table, "POST", row)

    def update(self, row: dict[str, Any]) -> "TableMutation":
        return TableMutation(self.client, self.table, "PATCH", row, list(self.filters))

    def delete(self) -> "TableMutation":
        return TableMutation(self.client, self.table, "DELETE", None, list(self.filters))

    def upsert(self, row: dict[str, Any], *, on_conflict: str = "store_key") -> "TableMutation":
        return TableMutation(
            self.client,
            self.table,
            "POST",
            row,
            prefer=f"resolution=merge-duplicates,return=representation",
            on_conflict=on_conflict,
        )


@dataclass
class TableMutation:
    client: SupabaseRestClient
    table: str
    method: str
    row: dict[str, Any] | None
    filters: list[tuple[str, str, Any]] = field(default_factory=list)
    prefer: str = "return=representation"
    on_conflict: str | None = None

    def eq(self, column: str, value: Any) -> "TableMutation":
        self.filters.append((column, "eq", value))
        return self

    def execute(self) -> SimpleNamespace:
        if self.method in {"PATCH", "DELETE"} and not self.filters:
            raise RuntimeError(f"Refusing to {self.method} {self.table} without filters")
        params: list[tuple[str, str]] = []
        for column, op, value in self.filters:
            params.append((column, f"{op}.{value}"))
        if self.on_conflict:
            params.append(("on_conflict", self.on_conflict))
        query = urllib.parse.urlencode(params)
        url = f"{self.client.base_url}/rest/v1/{urllib.parse.quote(self.table)}"
        if query:
            url = f"{url}?{query}"
        headers = {
            "apikey": self.client.api_key,
            "Authorization": f"Bearer {self.client.api_key}",
            "Accept": "application/json",
            "Prefer": self.prefer,
        }
        payload: Any
        if self.method == "DELETE":
            payload = None
        else:
            headers["Content-Type"] = "application/json"
            payload = self.row
        rows = _curl_mutate(self.method, url, headers, payload)
        return SimpleNamespace(data=rows, count=len(rows))
