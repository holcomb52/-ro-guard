"""Read-only diagnostic pod snapshot for the Ops Command mobile API.

Pods, people, and assignments live in the Fixed Ops Hub Supabase project
(ref qpgvqntjmuyfundbojbu). Those tables are service_role only. This client
requires FIXED_OPS_SUPABASE_URL and FIXED_OPS_SUPABASE_SERVICE_KEY. It does
not read FIXED_OPS_SUPABASE_KEY and it does not fall back to the RO Guard
project the way get_fixed_ops_client() does.

Each pod includes status. Each person includes assigned_pods with the pod's
id, name, number, serial, notes, status, and the people on that pod. Writes
live in jarvis.diagnostic_pods_write and use this same client. This module
only reads and shapes rows.
"""

from __future__ import annotations

import os
import re
from datetime import datetime, timezone
from typing import Any

from jarvis.supabase_rest import SupabaseRestClient, normalize_supabase_url

FIXED_OPS_PODS_PROJECT_REF = "qpgvqntjmuyfundbojbu"
FIXED_OPS_PODS_URL = f"https://{FIXED_OPS_PODS_PROJECT_REF}.supabase.co"

_COUNT_KEYS = ("pods", "technicians", "advisors", "assigned", "unassigned")
_PAGE_SIZE = 1000
_MAX_ROWS = 5000
_ADVISOR_ROLES = {"advisor", "serviceadvisor"}
POD_STATUSES = ("in_service", "spare", "repair", "retired")
# Shop pods store the Bright Star MDP id as MDP plus digits, with no hyphen
# (MDP536374, MDP00075). The label prints a hyphen (MDP-536356).
_MDP_SERIAL = re.compile(r"^MDP-?(\d+)$")


class FixedOpsPodsNotConfigured(Exception):
    """Fixed Ops Hub service credentials are missing or point at another project."""


def _env(name: str) -> str:
    return os.getenv(name, "").strip().strip('"').strip("'")


def get_fixed_ops_pods_client() -> SupabaseRestClient:
    """Return a Fixed Ops Hub client for diagnostic pods.

    Raises FixedOpsPodsNotConfigured when FIXED_OPS_SUPABASE_URL or
    FIXED_OPS_SUPABASE_SERVICE_KEY is missing, or when the URL is not the
    Fixed Ops Hub project. Never falls back to RO Guard.
    """
    url = _env("FIXED_OPS_SUPABASE_URL")
    key = _env("FIXED_OPS_SUPABASE_SERVICE_KEY")
    if not url or not key:
        raise FixedOpsPodsNotConfigured(
            "Set FIXED_OPS_SUPABASE_URL and FIXED_OPS_SUPABASE_SERVICE_KEY. "
            "Diagnostic pods do not fall back to RO Guard."
        )
    try:
        normalized = normalize_supabase_url(url)
    except Exception as exc:
        raise FixedOpsPodsNotConfigured(
            "FIXED_OPS_SUPABASE_URL is not a valid Supabase project URL."
        ) from exc
    if normalized.lower() != FIXED_OPS_PODS_URL:
        raise FixedOpsPodsNotConfigured(
            "FIXED_OPS_SUPABASE_URL must be the Fixed Ops Hub project "
            f"({FIXED_OPS_PODS_PROJECT_REF})."
        )
    return SupabaseRestClient(base_url=normalized, api_key=key)


def _clean(value: object) -> str:
    return " ".join(str(value or "").split())


def serial_match_key(value: object) -> str:
    """Compare key for a pod serial.

    MDP numbers match regardless of case, spaces, or a single hyphen after MDP.
    Leading zeros stay put, so MDP00075 does not match MDP75. Other serials
    match with case and surrounding space ignored, and internal spaces kept.
    """
    collapsed = " ".join(str(value or "").split())
    compact = collapsed.replace(" ", "").upper()
    match = _MDP_SERIAL.fullmatch(compact)
    if match:
        return "MDP" + match.group(1)
    return collapsed.casefold()


def canonical_pod_serial(value: str) -> str:
    """Form to store or show. MDP numbers match the rows already in diagnostic_pods."""
    collapsed = " ".join(str(value or "").split())
    compact = collapsed.replace(" ", "").upper()
    match = _MDP_SERIAL.fullmatch(compact)
    if match:
        return "MDP" + match.group(1)
    return collapsed


def _split_person_name(name: str) -> tuple[str, str]:
    """Return (last, first) for 'First Last' or 'Last, First'."""
    text = " ".join(name.split())
    if not text:
        return "", ""
    if "," in text:
        last, _, rest = text.partition(",")
        return last.strip(), " ".join(rest.split())
    parts = text.split()
    if len(parts) == 1:
        return parts[0], ""
    return parts[-1], " ".join(parts[:-1])


def _person_name_parts(row: dict) -> tuple[str, str, str]:
    """Return (display, last, first). Prefer first/last columns when present."""
    first = _clean(row.get("first_name") or row.get("first"))
    last = _clean(row.get("last_name") or row.get("last"))
    if first or last:
        display = " ".join(part for part in (first, last) if part)
        return display, last, first
    display = _clean(row.get("name"))
    last, first = _split_person_name(display)
    return display, last, first


def _name_sort_key(last: str, first: str, display: str, row_id: str) -> tuple:
    return (last.casefold(), first.casefold(), display.casefold(), row_id.casefold())


def _natural_key(value: str) -> tuple:
    """Case-insensitive natural order so 'Pod 2' sorts before 'Pod 10'."""
    pieces: list[tuple] = []
    for part in re.split(r"(\d+)", value.casefold()):
        if not part:
            continue
        if part.isdigit():
            pieces.append((0, int(part)))
        else:
            pieces.append((1, part))
    return tuple(pieces)


def _role(value: object) -> str:
    role = str(value or "").strip().lower().replace("-", " ").replace("_", " ")
    role = "".join(role.split())
    if role in _ADVISOR_ROLES:
        return "advisor"
    return "technician"


def _status(value: object) -> str:
    status = str(value or "").strip()
    if status in POD_STATUSES:
        return status
    return "in_service"


def _pod_sort_tuple(pod: dict) -> tuple:
    return (
        _natural_key(str(pod.get("name") or pod.get("number") or "")),
        _natural_key(str(pod.get("number") or "")),
        str(pod.get("id") or "").casefold(),
    )


def _pod_fields(row: dict) -> dict[str, str] | None:
    pod_id = _clean(row.get("id"))
    if not pod_id:
        return None
    name = _clean(row.get("name"))
    number = _clean(row.get("number") if row.get("number") not in (None, "") else row.get("pod_number"))
    if not name:
        name = number
    if not number:
        number = name
    serial_value = row.get("serial_number", row.get("serial"))
    return {
        "id": pod_id,
        "name": name,
        "number": number,
        "serial": _clean(serial_value),
        "notes": str(row.get("notes") or "").strip(),
        "status": _status(row.get("status")),
    }


def _person_fields(row: dict) -> dict[str, Any] | None:
    person_id = _clean(row.get("id"))
    if not person_id:
        return None
    display, last, first = _person_name_parts(row)
    return {
        "id": person_id,
        "name": display,
        "role": _role(row.get("role")),
        "_sort": _name_sort_key(last, first, display, person_id),
    }


def shape_diagnostic_pods(
    pods: list[dict] | None,
    people: list[dict] | None,
    assignments: list[dict] | None,
    *,
    generated_at: str | None = None,
) -> dict[str, Any]:
    """Turn Fixed Ops rows into the mobile JSON shape. Does not touch the network."""
    people_by_id: dict[str, dict[str, Any]] = {}
    for row in people or []:
        if not isinstance(row, dict):
            continue
        person = _person_fields(row)
        if person is None or person["id"] in people_by_id:
            continue
        people_by_id[person["id"]] = person

    pods_by_id: dict[str, dict[str, str]] = {}
    for row in pods or []:
        if not isinstance(row, dict):
            continue
        pod = _pod_fields(row)
        if pod is None or pod["id"] in pods_by_id:
            continue
        pods_by_id[pod["id"]] = pod

    pod_people: dict[str, set[str]] = {pod_id: set() for pod_id in pods_by_id}
    person_pods: dict[str, set[str]] = {person_id: set() for person_id in people_by_id}
    for row in assignments or []:
        if not isinstance(row, dict):
            continue
        pod_id = _clean(row.get("pod_id"))
        person_id = _clean(row.get("tech_id") or row.get("person_id"))
        if pod_id not in pods_by_id or person_id not in people_by_id:
            continue
        pod_people[pod_id].add(person_id)
        person_pods[person_id].add(pod_id)

    def _people_on_pod(person_ids: set[str], role: str) -> list[dict[str, str]]:
        chosen = [people_by_id[person_id] for person_id in person_ids if people_by_id[person_id]["role"] == role]
        chosen.sort(key=lambda person: person["_sort"])
        return [{"id": person["id"], "name": person["name"]} for person in chosen]

    pod_rows: list[dict[str, Any]] = []
    for pod in pods_by_id.values():
        assigned_ids = pod_people[pod["id"]]
        pod_rows.append(
            {
                "id": pod["id"],
                "name": pod["name"],
                "number": pod["number"],
                "serial": pod["serial"],
                "notes": pod["notes"],
                "status": pod["status"],
                "technicians": _people_on_pod(assigned_ids, "technician"),
                "advisors": _people_on_pod(assigned_ids, "advisor"),
                "_sort": _pod_sort_tuple(pod),
            }
        )
    pod_rows.sort(key=lambda pod: pod["_sort"])
    for pod in pod_rows:
        pod.pop("_sort", None)
    shaped_by_id = {pod["id"]: pod for pod in pod_rows}

    def _roster(role: str) -> list[dict[str, Any]]:
        roster: list[dict[str, Any]] = []
        for person in people_by_id.values():
            if person["role"] != role:
                continue
            assigned = [shaped_by_id[pod_id] for pod_id in person_pods[person["id"]]]
            assigned.sort(key=_pod_sort_tuple)
            roster.append(
                {
                    "id": person["id"],
                    "name": person["name"],
                    "pods": [pod["name"] for pod in assigned],
                    "assigned_pods": assigned,
                    "_sort": person["_sort"],
                }
            )
        roster.sort(key=lambda person: person["_sort"])
        for person in roster:
            person.pop("_sort", None)
        return roster

    technicians = _roster("technician")
    advisors = _roster("advisor")
    assigned = sum(1 for person_ids in pod_people.values() if person_ids)
    pod_count = len(pod_rows)
    when = generated_at or datetime.now(timezone.utc).isoformat()
    return {
        "pods": pod_rows,
        "technicians": technicians,
        "advisors": advisors,
        "counts": {
            "pods": pod_count,
            "technicians": len(technicians),
            "advisors": len(advisors),
            "assigned": assigned,
            "unassigned": pod_count - assigned,
        },
        "generated_at": when,
    }


def _row_identity(table: str, row: dict) -> tuple[str, str]:
    if table == "diagnostic_pod_assignments":
        return (_clean(row.get("pod_id")), _clean(row.get("tech_id") or row.get("person_id")))
    return (_clean(row.get("id")), "")


def _select_all(client: SupabaseRestClient, table: str, columns: str) -> list[dict]:
    """Read-only page through a table. Never inserts, updates, or deletes."""
    rows: list[dict] = []
    seen: set[tuple[str, str]] = set()
    offset = 0
    while offset < _MAX_ROWS:
        result = client.table(table).select(columns).range(offset, offset + _PAGE_SIZE - 1).execute()
        batch = [row for row in (result.data or []) if isinstance(row, dict)]
        if not batch:
            break
        fresh = [row for row in batch if _row_identity(table, row) not in seen]
        if not fresh:
            break
        for row in fresh:
            seen.add(_row_identity(table, row))
        rows.extend(fresh)
        if len(batch) < _PAGE_SIZE:
            break
        offset += _PAGE_SIZE
    return rows


def build_diagnostic_pods_snapshot(client: SupabaseRestClient | None = None) -> dict[str, Any]:
    """Load pods, people, and assignments and shape them. Reads only."""
    active = client if client is not None else get_fixed_ops_pods_client()
    pods = _select_all(active, "diagnostic_pods", "*")
    people = _select_all(active, "diagnostic_pod_techs", "*")
    assignments = _select_all(active, "diagnostic_pod_assignments", "pod_id,tech_id")
    return shape_diagnostic_pods(pods, people, assignments)


def _fixed_ops_unavailable(exc: FixedOpsPodsNotConfigured) -> tuple[int, dict[str, Any]]:
    body: dict[str, Any] = {"error": "fixed_ops_not_configured"}
    detail = str(exc).strip()
    if detail:
        body["detail"] = detail
    return 503, body


def diagnostic_pods_http_payload() -> tuple[int, dict[str, Any]]:
    """Status and JSON for GET /v1/pods. 503 when Fixed Ops Hub is not configured."""
    try:
        return 200, build_diagnostic_pods_snapshot()
    except FixedOpsPodsNotConfigured as exc:
        return _fixed_ops_unavailable(exc)


def lookup_diagnostic_pod_http(
    serial: str,
    client: SupabaseRestClient | None = None,
) -> tuple[int, dict[str, Any]]:
    """GET /v1/pods/lookup. Reads only. 404 when no pod has that serial."""
    if not isinstance(serial, str) or not serial.strip():
        return 400, {"error": "invalid", "detail": "Enter a serial."}
    display = canonical_pod_serial(serial)
    if not display:
        return 400, {"error": "invalid", "detail": "Enter a serial."}
    try:
        active = client if client is not None else get_fixed_ops_pods_client()
        board = build_diagnostic_pods_snapshot(active)
    except FixedOpsPodsNotConfigured as exc:
        return _fixed_ops_unavailable(exc)
    key = serial_match_key(serial)
    matches = [
        pod
        for pod in board.get("pods") or []
        if isinstance(pod, dict) and pod.get("serial") and serial_match_key(pod.get("serial")) == key
    ]
    if not matches:
        return 404, {
            "error": "not_found",
            "detail": f"No pod with serial {display}.",
            "serial": display,
        }
    return 200, {
        "serial": display,
        "pod": matches[0] if len(matches) == 1 else None,
        "pods": matches,
    }


def _safe_error(exc: Exception) -> str:
    text = str(exc)
    text = re.sub(r"eyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+", "[redacted]", text)
    return text[:300]


def diagnostic_pods_counts_summary() -> dict[str, Any] | None:
    """Counts only, for /v1/snapshot. None when unconfigured or the read fails."""
    try:
        status, payload = diagnostic_pods_http_payload()
    except Exception as exc:
        print(f"[mobile-api] diagnostic pods summary skipped: {_safe_error(exc)}")
        return None
    if status != 200 or not isinstance(payload, dict):
        return None
    raw = payload.get("counts")
    if not isinstance(raw, dict):
        return None
    try:
        counts = {key: int(raw[key]) for key in _COUNT_KEYS}
    except (KeyError, TypeError, ValueError):
        return None
    return {"counts": counts}
