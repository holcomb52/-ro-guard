"""Direct PostgREST reads for JARVIS — macOS curl only (no httpx/proxy)."""

from __future__ import annotations

import json
import subprocess
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any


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
    if not body.strip():
        return []
    data = json.loads(body)
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        return [data]
    return []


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


def Path_read(path: str) -> str:
    with open(path, encoding="utf-8") as handle:
        return handle.read()


@dataclass
class SupabaseRestClient:
    base_url: str
    api_key: str

    def __post_init__(self) -> None:
        self.base_url = self.base_url.rstrip("/")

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
