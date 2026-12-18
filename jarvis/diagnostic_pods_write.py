"""Write diagnostic pods for the Ops Command mobile API.

Creates pods, adds technicians and service advisors, and replaces assignments.
Matches Fixed Ops Hub validation (jarvis names, duplicate checks, statuses, and
roles). Writes only diagnostic_pods, diagnostic_pod_techs, and
diagnostic_pod_assignments. Never changes schema and never touches another table.

Uses get_fixed_ops_pods_client(). Missing Fixed Ops credentials return 503
{"error": "fixed_ops_not_configured"} and do not fall back to RO Guard.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any
from urllib.parse import unquote, urlparse

from jarvis.diagnostic_pods_snapshot import (
    FixedOpsPodsNotConfigured,
    _clean,
    _person_fields,
    _pod_fields,
    _select_all,
    build_diagnostic_pods_snapshot,
    canonical_pod_serial,
    get_fixed_ops_pods_client,
    serial_match_key,
)

PODS_TABLE = "diagnostic_pods"
PEOPLE_TABLE = "diagnostic_pod_techs"
ASSIGNMENTS_TABLE = "diagnostic_pod_assignments"

_NAME_LIMIT = 120
_NOTES_LIMIT = 2000
_CHOOSE_ROLE = "Choose technician or service advisor."
_CHOOSE_STATUS = "Choose a status: in service, spare, out for repair, or retired."
_ASSIGNMENT_FIELDS = "Send technician_ids and advisor_ids, or person_ids."
_ROLE_LABELS = {
    "technician": "Technician",
    "advisor": "Service advisor",
}
_STATUS_INPUT = {
    "in_service": "in_service",
    "inservice": "in_service",
    "in service": "in_service",
    "spare": "spare",
    "repair": "repair",
    "out for repair": "repair",
    "outforrepair": "repair",
    "retired": "retired",
}
_POD_WRITE_FIELDS = {
    "name",
    "number",
    "serial",
    "serial_number",
    "notes",
    "status",
    "technician_ids",
    "advisor_ids",
    "person_ids",
}
_PERSON_WRITE_FIELDS = {"name", "role"}
_POD_ASSIGN_FIELDS = {"technician_ids", "advisor_ids", "person_ids"}
_PERSON_ASSIGN_FIELDS = {"pod_ids"}


class DiagnosticPodWriteError(Exception):
    """A pod write the API can return as JSON."""

    def __init__(self, error: str, detail: str, status: int = 400) -> None:
        self.error = error
        self.detail = detail
        self.status = status
        super().__init__(detail)


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _reject_unknown(body: dict, allowed: set[str]) -> None:
    unknown = sorted(set(body) - allowed)
    if unknown:
        raise DiagnosticPodWriteError("invalid", f"Unknown field: {unknown[0]}.", 400)


def _clean_name(value: object, *, label: str) -> str:
    if not isinstance(value, str):
        raise DiagnosticPodWriteError("invalid", f"Enter a {label.lower()}.", 400)
    name = " ".join(value.split())
    if not name:
        raise DiagnosticPodWriteError("invalid", f"Enter a {label.lower()}.", 400)
    if len(name) > _NAME_LIMIT:
        raise DiagnosticPodWriteError(
            "invalid",
            f"{label} must be {_NAME_LIMIT} characters or fewer.",
            400,
        )
    return name


def _clean_serial(value: object) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise DiagnosticPodWriteError(
            "invalid",
            f"Serial / device ID must be {_NAME_LIMIT} characters or fewer.",
            400,
        )
    serial = " ".join(value.split())
    if len(serial) > _NAME_LIMIT:
        raise DiagnosticPodWriteError(
            "invalid",
            f"Serial / device ID must be {_NAME_LIMIT} characters or fewer.",
            400,
        )
    return canonical_pod_serial(serial)


def _clean_notes(value: object) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise DiagnosticPodWriteError("invalid", "Notes must be text.", 400)
    notes = value.strip()
    if len(notes) > _NOTES_LIMIT:
        raise DiagnosticPodWriteError(
            "invalid",
            f"Notes must be {_NOTES_LIMIT} characters or fewer.",
            400,
        )
    return notes


def _clean_status(value: object) -> str:
    if value is None:
        return "in_service"
    if not isinstance(value, str):
        raise DiagnosticPodWriteError("invalid", _CHOOSE_STATUS, 400)
    text = " ".join(value.strip().lower().replace("-", " ").replace("_", " ").split())
    if not text:
        return "in_service"
    status = _STATUS_INPUT.get(text) or _STATUS_INPUT.get(text.replace(" ", ""))
    if status is None:
        raise DiagnosticPodWriteError("invalid", _CHOOSE_STATUS, 400)
    return status


def _clean_role(value: object) -> str:
    if not isinstance(value, str):
        raise DiagnosticPodWriteError("invalid", _CHOOSE_ROLE, 400)
    compact = "".join(value.strip().lower().replace("-", " ").replace("_", " ").split())
    if compact == "technician":
        return "technician"
    if compact in {"advisor", "serviceadvisor"}:
        return "advisor"
    raise DiagnosticPodWriteError("invalid", _CHOOSE_ROLE, 400)


def _id_list(value: object, key: str) -> list[str]:
    if not isinstance(value, list):
        raise DiagnosticPodWriteError("invalid", f"{key} must be a list.", 400)
    tokens: list[str] = []
    for item in value:
        if item is None:
            continue
        if not isinstance(item, str):
            raise DiagnosticPodWriteError("invalid", f"{key} must be a list of ids.", 400)
        text = " ".join(item.split())
        if text:
            tokens.append(text)
    return tokens


def _assignment_shape(body: dict, *, required: bool) -> None:
    has_people = "person_ids" in body
    has_techs = "technician_ids" in body
    has_advisors = "advisor_ids" in body
    if has_people and (has_techs or has_advisors):
        raise DiagnosticPodWriteError("invalid", _ASSIGNMENT_FIELDS, 400)
    if has_people:
        _id_list(body.get("person_ids"), "person_ids")
        return
    if has_techs or has_advisors:
        if not (has_techs and has_advisors):
            raise DiagnosticPodWriteError("invalid", _ASSIGNMENT_FIELDS, 400)
        _id_list(body.get("technician_ids"), "technician_ids")
        _id_list(body.get("advisor_ids"), "advisor_ids")
        return
    if required:
        raise DiagnosticPodWriteError("invalid", _ASSIGNMENT_FIELDS, 400)


def _pod_name_from_body(body: dict) -> str:
    has_name = "name" in body
    has_number = "number" in body
    if not has_name and not has_number:
        raise DiagnosticPodWriteError("invalid", "Enter a pod name.", 400)
    name = _clean_name(body.get("name"), label="Pod name") if has_name else ""
    number = _clean_name(body.get("number"), label="Pod name") if has_number else ""
    if has_name and has_number and name.casefold() != number.casefold():
        raise DiagnosticPodWriteError("invalid", "Send the pod name once.", 400)
    return name or number


def _serial_from_body(body: dict) -> str:
    has_serial = "serial" in body
    has_serial_number = "serial_number" in body
    serial = _clean_serial(body.get("serial")) if has_serial else ""
    serial_number = _clean_serial(body.get("serial_number")) if has_serial_number else ""
    if has_serial and has_serial_number and serial.casefold() != serial_number.casefold():
        raise DiagnosticPodWriteError("invalid", "Send serial once.", 400)
    if has_serial_number:
        return serial_number
    return serial


def _load(client: Any) -> tuple[list[dict], list[dict], list[dict]]:
    pods = _select_all(client, PODS_TABLE, "*")
    people = _select_all(client, PEOPLE_TABLE, "*")
    assignments = _select_all(client, ASSIGNMENTS_TABLE, "*")
    return pods, people, assignments


def _pod_records(rows: list[dict]) -> list[dict[str, str]]:
    records: list[dict[str, str]] = []
    seen: set[str] = set()
    for row in rows:
        pod = _pod_fields(row)
        if pod is None or pod["id"] in seen:
            continue
        seen.add(pod["id"])
        records.append(pod)
    return records


def _people_records(rows: list[dict]) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in rows:
        person = _person_fields(row)
        if person is None or person["id"] in seen:
            continue
        seen.add(person["id"])
        records.append(person)
    return records


def _find_by_id_or_name(records: list[dict], token: str) -> dict | None:
    text = " ".join(str(token or "").split())
    if not text:
        return None
    key = text.casefold()
    for record in records:
        if str(record.get("id") or "").casefold() == key:
            return record
    for record in records:
        if str(record.get("name") or "").casefold() == key:
            return record
    return None


def _resolve_tokens(
    tokens: list[str],
    records: list[dict],
    *,
    missing: str,
) -> list[str]:
    resolved: list[str] = []
    seen: set[str] = set()
    for token in tokens:
        found = _find_by_id_or_name(records, token)
        if found is None:
            raise DiagnosticPodWriteError("not_found", missing, 404)
        record_id = str(found["id"])
        if record_id in seen:
            continue
        seen.add(record_id)
        resolved.append(record_id)
    return resolved


def _desired_people(body: dict, people: list[dict]) -> list[str]:
    records = _people_records(people)
    if "person_ids" in body:
        return _resolve_tokens(
            _id_list(body.get("person_ids"), "person_ids"),
            records,
            missing="That person is no longer on the list.",
        )
    technicians = _resolve_tokens(
        _id_list(body.get("technician_ids"), "technician_ids"),
        records,
        missing="That person is no longer on the list.",
    )
    advisors = _resolve_tokens(
        _id_list(body.get("advisor_ids"), "advisor_ids"),
        records,
        missing="That person is no longer on the list.",
    )
    merged: list[str] = []
    seen: set[str] = set()
    for person_id in technicians + advisors:
        if person_id in seen:
            continue
        seen.add(person_id)
        merged.append(person_id)
    return merged


def _assert_unique_pod_name(records: list[dict[str, str]], name: str) -> None:
    key = name.casefold()
    for pod in records:
        if pod["name"].casefold() == key:
            raise DiagnosticPodWriteError("duplicate_name", f"{name} is already on the list.", 409)


def _assert_unique_serial(records: list[dict[str, str]], serial: str, exclude_id: str = "") -> None:
    if not serial:
        return
    key = serial_match_key(serial)
    for pod in records:
        if pod["id"] == exclude_id:
            continue
        if pod["serial"] and serial_match_key(pod["serial"]) == key:
            raise DiagnosticPodWriteError(
                "duplicate_serial",
                f"Serial {serial} is already on {pod['name']}.",
                409,
            )


def _assert_unique_person(records: list[dict], name: str, role: str) -> None:
    key = name.casefold()
    for person in records:
        if str(person.get("name") or "").casefold() != key:
            continue
        if person.get("role") != role:
            label = _ROLE_LABELS.get(str(person.get("role") or ""), "Technician").lower()
            raise DiagnosticPodWriteError(
                "duplicate_name",
                f"{name} is already on the {label} list.",
                409,
            )
        raise DiagnosticPodWriteError("duplicate_name", f"{name} is already on the list.", 409)


def _raise_if_duplicate(exc: RuntimeError) -> None:
    text = str(exc)
    lowered = text.lower()
    if "23505" not in text and "duplicate key" not in lowered:
        return
    if "serial" in lowered:
        raise DiagnosticPodWriteError(
            "duplicate_serial",
            "That serial is already on the list.",
            409,
        ) from exc
    raise DiagnosticPodWriteError(
        "duplicate_name",
        "That name is already on the list.",
        409,
    ) from exc


def _mutate(mutation: Any) -> Any:
    try:
        return mutation.execute()
    except RuntimeError as exc:
        _raise_if_duplicate(exc)
        raise


def _assignment_order(assignments: list[dict], pod_id: str) -> list[str]:
    wanted = pod_id.casefold()
    ranked: list[tuple[int, int, str]] = []
    for index, row in enumerate(assignments):
        if _clean(row.get("pod_id")).casefold() != wanted:
            continue
        tech_id = _clean(row.get("tech_id") or row.get("person_id"))
        if not tech_id:
            continue
        try:
            position = int(row.get("position"))
        except (TypeError, ValueError):
            position = index
        ranked.append((position, index, tech_id))
    ranked.sort()
    ordered: list[str] = []
    seen: set[str] = set()
    for _position, _index, tech_id in ranked:
        key = tech_id.casefold()
        if key in seen:
            continue
        seen.add(key)
        ordered.append(tech_id)
    return ordered


def _sync_pod_people(
    client: Any,
    pod_id: str,
    desired: list[str],
    assignments: list[dict],
    now: str,
) -> bool:
    current = _assignment_order(assignments, pod_id)
    if current == desired:
        return False
    current_index = {tech_id: index for index, tech_id in enumerate(current)}
    desired_set = set(desired)
    for tech_id in current:
        if tech_id not in desired_set:
            _mutate(
                client.table(ASSIGNMENTS_TABLE).delete().eq("pod_id", pod_id).eq("tech_id", tech_id)
            )
    for index, tech_id in enumerate(desired):
        if current_index.get(tech_id) == index:
            continue
        _mutate(
            client.table(ASSIGNMENTS_TABLE).upsert(
                {"pod_id": pod_id, "tech_id": tech_id, "position": index},
                on_conflict="pod_id,tech_id",
            )
        )
    _mutate(client.table(PODS_TABLE).update({"updated_at": now}).eq("id", pod_id))
    return True


def _rollback_created_pod(client: Any, pod_id: str, tech_ids: list[str]) -> None:
    for tech_id in tech_ids:
        try:
            _mutate(
                client.table(ASSIGNMENTS_TABLE).delete().eq("pod_id", pod_id).eq("tech_id", tech_id)
            )
        except Exception:
            continue
    try:
        _mutate(client.table(PODS_TABLE).delete().eq("id", pod_id))
    except Exception:
        return


def _board(client: Any) -> dict[str, Any]:
    board = build_diagnostic_pods_snapshot(client)
    if not isinstance(board, dict):
        raise RuntimeError("Diagnostic pod board was not readable")
    return board


def _with_pod(board: dict[str, Any], pod_id: str) -> dict[str, Any]:
    payload = dict(board)
    for pod in board.get("pods") or []:
        if isinstance(pod, dict) and pod.get("id") == pod_id:
            payload["pod"] = pod
            return payload
    raise RuntimeError("Saved pod was not readable")


def _with_person(board: dict[str, Any], person_id: str, role: str) -> dict[str, Any]:
    roster_key = "advisors" if role == "advisor" else "technicians"
    payload = dict(board)
    for person in board.get(roster_key) or []:
        if not isinstance(person, dict) or person.get("id") != person_id:
            continue
        payload["person"] = {
            "id": person["id"],
            "name": person["name"],
            "role": role,
            "pods": person.get("pods") or [],
            "assigned_pods": person.get("assigned_pods") or [],
        }
        return payload
    raise RuntimeError("Saved person was not readable")


def _create_pod(client: Any, body: dict) -> tuple[int, dict[str, Any]]:
    _reject_unknown(body, _POD_WRITE_FIELDS)
    name = _pod_name_from_body(body)
    serial = _serial_from_body(body)
    notes = _clean_notes(body.get("notes")) if "notes" in body else ""
    status = _clean_status(body.get("status")) if "status" in body else "in_service"
    _assignment_shape(body, required=False)
    pods, people, _assignments = _load(client)
    records = _pod_records(pods)
    _assert_unique_pod_name(records, name)
    _assert_unique_serial(records, serial)
    desired = _desired_people(body, people) if any(
        key in body for key in ("person_ids", "technician_ids", "advisor_ids")
    ) else []
    now = _now()
    pod_id = str(uuid.uuid4())
    inserted: list[str] = []
    try:
        _mutate(
            client.table(PODS_TABLE).insert(
                {
                    "id": pod_id,
                    "name": name,
                    "serial_number": serial or None,
                    "notes": notes,
                    "status": status,
                    "created_at": now,
                    "updated_at": now,
                }
            )
        )
        for index, tech_id in enumerate(desired):
            _mutate(
                client.table(ASSIGNMENTS_TABLE).insert(
                    {"pod_id": pod_id, "tech_id": tech_id, "position": index}
                )
            )
            inserted.append(tech_id)
    except Exception:
        _rollback_created_pod(client, pod_id, inserted)
        raise
    return 201, _with_pod(_board(client), pod_id)


def _create_person(client: Any, body: dict) -> tuple[int, dict[str, Any]]:
    _reject_unknown(body, _PERSON_WRITE_FIELDS)
    if "role" not in body:
        raise DiagnosticPodWriteError("invalid", _CHOOSE_ROLE, 400)
    role = _clean_role(body.get("role"))
    label = "Service advisor name" if role == "advisor" else "Technician name"
    if "name" not in body:
        raise DiagnosticPodWriteError("invalid", f"Enter a {label.lower()}.", 400)
    name = _clean_name(body.get("name"), label=label)
    _pods, people, _assignments = _load(client)
    _assert_unique_person(_people_records(people), name, role)
    now = _now()
    person_id = str(uuid.uuid4())
    _mutate(
        client.table(PEOPLE_TABLE).insert(
            {
                "id": person_id,
                "name": name,
                "role": role,
                "created_at": now,
                "updated_at": now,
            }
        )
    )
    return 201, _with_person(_board(client), person_id, role)


def _replace_pod_assignments(client: Any, pod_token: str, body: dict) -> tuple[int, dict[str, Any]]:
    _reject_unknown(body, _POD_ASSIGN_FIELDS)
    _assignment_shape(body, required=True)
    pods, people, assignments = _load(client)
    pod = _find_by_id_or_name(_pod_records(pods), pod_token)
    if pod is None:
        raise DiagnosticPodWriteError("not_found", "That pod is no longer on the list.", 404)
    desired = _desired_people(body, people)
    _sync_pod_people(client, str(pod["id"]), desired, assignments, _now())
    return 200, _with_pod(_board(client), str(pod["id"]))


def _apply_person_pods(
    client: Any,
    person_id: str,
    desired_pod_ids: list[str],
    pods: list[dict[str, str]],
    assignments: list[dict],
) -> None:
    desired_set = set(desired_pod_ids)
    now = _now()
    for pod in pods:
        pod_id = pod["id"]
        ordered = _assignment_order(assignments, pod_id)
        has = person_id in ordered
        want = pod_id in desired_set
        if want and not has:
            _sync_pod_people(client, pod_id, ordered + [person_id], assignments, now)
        elif not want and has:
            _sync_pod_people(
                client,
                pod_id,
                [tech_id for tech_id in ordered if tech_id != person_id],
                assignments,
                now,
            )


def _replace_person_pods(client: Any, person_token: str, body: dict) -> tuple[int, dict[str, Any]]:
    _reject_unknown(body, _PERSON_ASSIGN_FIELDS)
    if "pod_ids" not in body:
        raise DiagnosticPodWriteError("invalid", "Send pod_ids.", 400)
    _id_list(body.get("pod_ids"), "pod_ids")
    pods, people, assignments = _load(client)
    person = _find_by_id_or_name(_people_records(people), person_token)
    if person is None:
        raise DiagnosticPodWriteError("not_found", "That person is no longer on the list.", 404)
    desired = _resolve_tokens(
        _id_list(body.get("pod_ids"), "pod_ids"),
        _pod_records(pods),
        missing="That pod is no longer on the list.",
    )
    _apply_person_pods(client, str(person["id"]), desired, _pod_records(pods), assignments)
    return 200, _with_person(_board(client), str(person["id"]), str(person["role"]))


def _unconfigured(exc: FixedOpsPodsNotConfigured) -> tuple[int, dict[str, Any]]:
    payload: dict[str, Any] = {"error": "fixed_ops_not_configured"}
    detail = str(exc).strip()
    if detail:
        payload["detail"] = detail
    return 503, payload


def match_diagnostic_pods_write(method: str, path: str) -> tuple[str, str | None] | None:
    """Return (action, resource id) for a pod write, or None when the path is not one."""
    parts = [unquote(part) for part in urlparse(path).path.strip("/").split("/") if part != ""]
    verb = (method or "").upper()
    if verb == "POST" and parts == ["v1", "pods"]:
        return ("create_pod", None)
    if verb == "POST" and parts == ["v1", "pods", "people"]:
        return ("create_person", None)
    if (
        verb == "PUT"
        and len(parts) == 4
        and parts[0] == "v1"
        and parts[1] == "pods"
        and parts[3] == "assignments"
    ):
        pod_id = parts[2].strip()
        if not pod_id or pod_id.casefold() == "people":
            return None
        return ("pod_assignments", pod_id)
    if (
        verb == "PUT"
        and len(parts) == 5
        and parts[0] == "v1"
        and parts[1] == "pods"
        and parts[2] == "people"
        and parts[4] == "assignments"
    ):
        person_id = parts[3].strip()
        if not person_id:
            return None
        return ("person_assignments", person_id)
    return None


def perform_diagnostic_pods_write(
    method: str,
    path: str,
    body: dict,
    client: Any = None,
) -> tuple[int, dict[str, Any]] | None:
    """Run one pod write. None when method + path are not a pod write route."""
    matched = match_diagnostic_pods_write(method, path)
    if matched is None:
        return None
    if not isinstance(body, dict):
        return 400, {
            "error": "invalid_json",
            "detail": "Request body must be a JSON object.",
        }
    action, resource_id = matched
    try:
        active = client if client is not None else get_fixed_ops_pods_client()
    except FixedOpsPodsNotConfigured as exc:
        return _unconfigured(exc)
    try:
        if action == "create_pod":
            return _create_pod(active, body)
        if action == "create_person":
            return _create_person(active, body)
        if action == "pod_assignments":
            return _replace_pod_assignments(active, resource_id or "", body)
        if action == "person_assignments":
            return _replace_person_pods(active, resource_id or "", body)
    except DiagnosticPodWriteError as exc:
        return exc.status, {"error": exc.error, "detail": exc.detail}
    raise RuntimeError("Unknown diagnostic pod write")
