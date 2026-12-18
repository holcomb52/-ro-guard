"""Shape and write diagnostic pod rows without a database.

Run from the repo root:

    python tests/test_diagnostic_pods.py
"""

from __future__ import annotations

import copy
import json
import os
import sys
import threading
import unittest
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from jarvis.diagnostic_pods_snapshot import (  # noqa: E402
    FIXED_OPS_PODS_URL,
    FixedOpsPodsNotConfigured,
    _select_all,
    build_diagnostic_pods_snapshot,
    diagnostic_pods_counts_summary,
    diagnostic_pods_http_payload,
    get_fixed_ops_pods_client,
    lookup_diagnostic_pod_http,
    serial_match_key,
    shape_diagnostic_pods,
)
from jarvis.diagnostic_pods_write import (  # noqa: E402
    match_diagnostic_pods_write,
    perform_diagnostic_pods_write,
)
from jarvis.supabase_rest import SupabaseRestClient  # noqa: E402

_ENV_KEYS = (
    "FIXED_OPS_SUPABASE_URL",
    "FIXED_OPS_SUPABASE_SERVICE_KEY",
    "FIXED_OPS_SUPABASE_KEY",
    "PAYROLL_SUPABASE_URL",
    "PAYROLL_SUPABASE_KEY",
    "SUPABASE_URL",
    "SUPABASE_KEY",
)


class _Env(unittest.TestCase):
    def setUp(self) -> None:
        self._saved = {key: os.environ.get(key) for key in _ENV_KEYS}
        for key in _ENV_KEYS:
            os.environ.pop(key, None)

    def tearDown(self) -> None:
        for key, value in self._saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def _sample_rows():
    pods = [
        {"id": "p10", "name": "Pod 10", "serial_number": "S10", "notes": "spare unit", "status": "repair"},
        {"id": "p2", "name": "Pod 2", "serial_number": "  S2  ", "notes": None},
        {"id": "p1", "name": "WiTech 1", "serial_number": None, "notes": "front", "status": "spare"},
        {"id": "p3", "name": "Pod 3", "serial": "", "notes": "", "status": "broken"},
        {"id": "", "name": "skip me"},
    ]
    people = [
        {"id": "t1", "name": "Zoe Adams", "role": "technician"},
        {"id": "t2", "name": "amy adams", "role": "TECHNICIAN"},
        {"id": "t3", "name": "Bob Zane", "role": "technician"},
        {"id": "t4", "first_name": "Mary Ann", "last_name": "Smith", "role": "technician"},
        {"id": "t6", "name": "Smith, Aaron", "role": "technician"},
        {"id": "a1", "name": "Smith, Carla", "role": "advisor"},
        {"id": "a2", "name": "Dale Potts", "role": "Service Advisor"},
        {"id": "t5", "name": "No Pod", "role": "technician"},
        {"id": "t7", "name": "Pat Default", "role": ""},
        {"id": "", "name": "Nobody"},
    ]
    assignments = [
        {"pod_id": "p10", "tech_id": "t1"},
        {"pod_id": "p10", "tech_id": "t2"},
        {"pod_id": "p10", "tech_id": "t1"},
        {"pod_id": "p2", "tech_id": "t2"},
        {"pod_id": "p2", "tech_id": "a1"},
        {"pod_id": "p2", "tech_id": "t4"},
        {"pod_id": "p1", "tech_id": "a2"},
        {"pod_id": "p1", "tech_id": "t3"},
        {"pod_id": "missing", "tech_id": "t1"},
        {"pod_id": "p1", "tech_id": "missing"},
        {"pod_id": "p3", "person_id": ""},
    ]
    return pods, people, assignments


class ShapeTests(unittest.TestCase):
    def test_sorts_names_and_pods_and_counts(self) -> None:
        pods, people, assignments = _sample_rows()
        payload = shape_diagnostic_pods(
            pods,
            people,
            assignments,
            generated_at="2026-12-18T00:00:00+00:00",
        )

        self.assertEqual(
            [pod["name"] for pod in payload["pods"]],
            ["Pod 2", "Pod 3", "Pod 10", "WiTech 1"],
        )
        self.assertEqual(payload["pods"][0]["serial"], "S2")
        self.assertEqual(payload["pods"][0]["notes"], "")
        self.assertEqual(payload["pods"][0]["number"], "Pod 2")
        self.assertEqual(payload["pods"][0]["status"], "in_service")
        self.assertEqual(payload["pods"][1]["status"], "in_service")
        self.assertEqual(payload["pods"][2]["status"], "repair")
        self.assertEqual(payload["pods"][3]["status"], "spare")
        self.assertEqual(
            set(payload),
            {"pods", "technicians", "advisors", "counts", "generated_at"},
        )
        self.assertEqual(
            [person["name"] for person in payload["pods"][0]["technicians"]],
            ["amy adams", "Mary Ann Smith"],
        )
        self.assertEqual(
            [person["name"] for person in payload["pods"][0]["advisors"]],
            ["Smith, Carla"],
        )
        self.assertEqual(payload["pods"][1]["technicians"], [])
        self.assertEqual(payload["pods"][1]["advisors"], [])
        self.assertEqual(
            [person["name"] for person in payload["pods"][2]["technicians"]],
            ["amy adams", "Zoe Adams"],
        )

        self.assertEqual(
            [person["name"] for person in payload["technicians"]],
            [
                "amy adams",
                "Zoe Adams",
                "Pat Default",
                "No Pod",
                "Smith, Aaron",
                "Mary Ann Smith",
                "Bob Zane",
            ],
        )
        self.assertEqual(
            [person["name"] for person in payload["advisors"]],
            ["Dale Potts", "Smith, Carla"],
        )
        amy = next(person for person in payload["technicians"] if person["id"] == "t2")
        self.assertEqual(amy["pods"], ["Pod 2", "Pod 10"])
        self.assertEqual([pod["id"] for pod in amy["assigned_pods"]], ["p2", "p10"])
        self.assertEqual(amy["assigned_pods"][0]["serial"], "S2")
        self.assertEqual(amy["assigned_pods"][1]["serial"], "S10")
        self.assertEqual(amy["assigned_pods"][1]["notes"], "spare unit")
        self.assertEqual(amy["assigned_pods"][1]["status"], "repair")
        self.assertEqual(amy["assigned_pods"][1]["number"], "Pod 10")
        for assigned in amy["assigned_pods"]:
            match = next(pod for pod in payload["pods"] if pod["id"] == assigned["id"])
            self.assertEqual(assigned, match)
        unassigned = next(person for person in payload["technicians"] if person["id"] == "t5")
        self.assertEqual(unassigned["pods"], [])
        self.assertEqual(unassigned["assigned_pods"], [])
        for person in payload["technicians"] + payload["advisors"]:
            self.assertEqual(set(person), {"id", "name", "pods", "assigned_pods"})
            self.assertEqual(person["pods"], [pod["name"] for pod in person["assigned_pods"]])

        self.assertEqual(
            payload["counts"],
            {"pods": 4, "technicians": 7, "advisors": 2, "assigned": 3, "unassigned": 1},
        )
        self.assertEqual(payload["generated_at"], "2026-12-18T00:00:00+00:00")
        for pod in payload["pods"]:
            self.assertNotIn("_sort", pod)
            self.assertEqual(
                set(pod),
                {"id", "name", "number", "serial", "notes", "status", "technicians", "advisors"},
            )

    def test_distinct_number_and_last_comma_first(self) -> None:
        payload = shape_diagnostic_pods(
            [
                {"id": "b", "name": "Bay", "number": 10, "serial_number": "X"},
                {"id": "a", "name": "Bay", "number": 2, "serial_number": "Y"},
            ],
            [{"id": "p", "name": "nguyen,  LINH", "role": "advisor"}],
            [{"pod_id": "a", "tech_id": "p"}, {"pod_id": "b", "tech_id": "p"}],
            generated_at="t",
        )
        self.assertEqual([pod["id"] for pod in payload["pods"]], ["a", "b"])
        self.assertEqual(payload["pods"][0]["number"], "2")
        self.assertEqual(payload["pods"][0]["status"], "in_service")
        self.assertEqual(payload["advisors"][0]["name"], "nguyen, LINH")
        self.assertEqual(payload["advisors"][0]["pods"], ["Bay", "Bay"])
        self.assertEqual(
            [pod["id"] for pod in payload["advisors"][0]["assigned_pods"]],
            ["a", "b"],
        )
        self.assertEqual(payload["advisors"][0]["assigned_pods"][0]["serial"], "Y")
        self.assertEqual(payload["advisors"][0]["assigned_pods"][1]["serial"], "X")

    def test_does_not_mutate_inputs(self) -> None:
        pods, people, assignments = _sample_rows()
        before = (repr(pods), repr(people), repr(assignments))
        shape_diagnostic_pods(pods, people, assignments, generated_at="t")
        self.assertEqual(before, (repr(pods), repr(people), repr(assignments)))


class _FakeQuery:
    def __init__(self, client: "_FakeClient", table: str) -> None:
        self.client = client
        self.table = table
        self.span = None

    def select(self, columns: str = "*") -> "_FakeQuery":
        self.client.calls.append(("select", self.table, columns))
        return self

    def range(self, start: int, end: int) -> "_FakeQuery":
        self.span = (start, end)
        return self

    def insert(self, *_args, **_kwargs):
        raise AssertionError("diagnostic pods must not insert")

    def update(self, *_args, **_kwargs):
        raise AssertionError("diagnostic pods must not update")

    def delete(self, *_args, **_kwargs):
        raise AssertionError("diagnostic pods must not delete")

    def execute(self) -> SimpleNamespace:
        self.client.calls.append(("execute", self.table, self.span))
        rows = self.client.tables.get(self.table, [])
        if self.client.repeat:
            return SimpleNamespace(data=list(rows))
        start = 0 if not self.span else self.span[0]
        end = len(rows) if not self.span else self.span[1] + 1
        return SimpleNamespace(data=rows[start:end])


class _FakeClient:
    def __init__(self, tables: dict, *, repeat: bool = False) -> None:
        self.tables = tables
        self.calls = []
        self.repeat = repeat

    def table(self, name: str) -> _FakeQuery:
        return _FakeQuery(self, name)


class ReadPathTests(unittest.TestCase):
    def test_build_reads_three_tables_and_does_not_write(self) -> None:
        pods, people, assignments = _sample_rows()
        client = _FakeClient(
            {
                "diagnostic_pods": pods,
                "diagnostic_pod_techs": people,
                "diagnostic_pod_assignments": assignments,
            }
        )
        payload = build_diagnostic_pods_snapshot(client)
        tables = [call[1] for call in client.calls if call[0] == "select"]
        self.assertEqual(
            tables,
            ["diagnostic_pods", "diagnostic_pod_techs", "diagnostic_pod_assignments"],
        )
        self.assertEqual(payload["counts"]["pods"], 4)
        self.assertTrue(all(call[0] in {"select", "execute"} for call in client.calls))

    def test_repeated_page_does_not_duplicate_rows(self) -> None:
        client = _FakeClient(
            {"diagnostic_pods": [{"id": "p1", "name": "Pod 1"}, {"id": "p2", "name": "Pod 2"}]},
            repeat=True,
        )
        with mock.patch("jarvis.diagnostic_pods_snapshot._PAGE_SIZE", 2):
            rows = _select_all(client, "diagnostic_pods", "*")
        self.assertEqual([row["id"] for row in rows], ["p1", "p2"])


class ClientTests(_Env):
    def test_missing_service_key_does_not_fall_back(self) -> None:
        os.environ["FIXED_OPS_SUPABASE_URL"] = FIXED_OPS_PODS_URL
        os.environ["FIXED_OPS_SUPABASE_KEY"] = "not-the-service-key"
        os.environ["PAYROLL_SUPABASE_URL"] = "https://payrollproj.supabase.co"
        os.environ["PAYROLL_SUPABASE_KEY"] = "payroll-key"
        os.environ["SUPABASE_URL"] = "https://roguardproj.supabase.co"
        os.environ["SUPABASE_KEY"] = "ro-guard-key"
        with self.assertRaises(FixedOpsPodsNotConfigured) as caught:
            get_fixed_ops_pods_client()
        message = str(caught.exception)
        self.assertNotIn("ro-guard-key", message)
        self.assertNotIn("not-the-service-key", message)
        self.assertNotIn("payroll-key", message)

    def test_wrong_project_is_rejected(self) -> None:
        os.environ["FIXED_OPS_SUPABASE_URL"] = "https://otherrrrrrrrrrrrr.supabase.co"
        os.environ["FIXED_OPS_SUPABASE_SERVICE_KEY"] = "service-role-test-value"
        with self.assertRaises(FixedOpsPodsNotConfigured) as caught:
            get_fixed_ops_pods_client()
        self.assertNotIn("service-role-test-value", str(caught.exception))

    def test_configured_client_uses_fixed_ops_service_key(self) -> None:
        os.environ["FIXED_OPS_SUPABASE_URL"] = f'"{FIXED_OPS_PODS_URL}/rest/v1"'
        os.environ["FIXED_OPS_SUPABASE_SERVICE_KEY"] = "'service-role-test-value'"
        os.environ["SUPABASE_URL"] = "https://roguardproj.supabase.co"
        os.environ["SUPABASE_KEY"] = "ro-guard-key"
        client = get_fixed_ops_pods_client()
        self.assertEqual(client.base_url, FIXED_OPS_PODS_URL)
        self.assertEqual(client.api_key, "service-role-test-value")

    def test_http_503_when_unconfigured(self) -> None:
        status, body = diagnostic_pods_http_payload()
        self.assertEqual(status, 503)
        self.assertEqual(body["error"], "fixed_ops_not_configured")
        self.assertIn("FIXED_OPS_SUPABASE_SERVICE_KEY", body["detail"])

    def test_lookup_503_when_unconfigured(self) -> None:
        os.environ["SUPABASE_KEY"] = "ro-guard-key"
        status, body = lookup_diagnostic_pod_http("MDP-536356")
        self.assertEqual(status, 503)
        self.assertEqual(body["error"], "fixed_ops_not_configured")
        self.assertNotIn("ro-guard-key", repr(body))

    def test_write_503_when_unconfigured_does_not_use_ro_guard(self) -> None:
        os.environ["SUPABASE_URL"] = "https://roguardproj.supabase.co"
        os.environ["SUPABASE_KEY"] = "ro-guard-key"
        os.environ["FIXED_OPS_SUPABASE_KEY"] = "not-the-service-key"
        status, body = perform_diagnostic_pods_write(
            "POST",
            "/v1/pods",
            {"name": "Pod 9"},
        )
        self.assertEqual(status, 503)
        self.assertEqual(body["error"], "fixed_ops_not_configured")
        self.assertNotIn("ro-guard-key", repr(body))
        self.assertNotIn("not-the-service-key", repr(body))

    def test_mutation_without_filters_is_refused(self) -> None:
        client = SupabaseRestClient(base_url=FIXED_OPS_PODS_URL, api_key="super-secret-test-value")
        with self.assertRaises(RuntimeError) as deleted:
            client.table("diagnostic_pod_assignments").delete().execute()
        with self.assertRaises(RuntimeError) as updated:
            client.table("diagnostic_pods").update({"notes": "x"}).execute()
        self.assertIn("DELETE", str(deleted.exception))
        self.assertIn("PATCH", str(updated.exception))
        self.assertNotIn("super-secret-test-value", str(deleted.exception))
        self.assertNotIn("super-secret-test-value", str(updated.exception))

    def test_snapshot_summary_omits_when_unconfigured(self) -> None:
        self.assertIsNone(diagnostic_pods_counts_summary())

    def test_snapshot_summary_omits_on_read_error(self) -> None:
        with mock.patch(
            "jarvis.diagnostic_pods_snapshot.build_diagnostic_pods_snapshot",
            side_effect=RuntimeError("down"),
        ):
            self.assertIsNone(diagnostic_pods_counts_summary())

    def test_snapshot_summary_is_counts_only(self) -> None:
        sample = shape_diagnostic_pods(*_sample_rows(), generated_at="t")
        with mock.patch(
            "jarvis.diagnostic_pods_snapshot.build_diagnostic_pods_snapshot",
            return_value=sample,
        ):
            summary = diagnostic_pods_counts_summary()
        self.assertEqual(set(summary), {"counts"})
        self.assertEqual(summary["counts"], sample["counts"])
        self.assertNotIn("WiTech", repr(summary))


_POD_TABLES = {
    "diagnostic_pods",
    "diagnostic_pod_techs",
    "diagnostic_pod_assignments",
}
_NOW = "2026-12-18T12:00:00+00:00"


class _MutableQuery:
    def __init__(self, client: "_MutableClient", table: str) -> None:
        self.client = client
        self.table = table
        self._op = "select"
        self._columns = "*"
        self._payload = None
        self._filters: list[tuple[str, object]] = []
        self._conflict = None

    def select(self, columns: str = "*") -> "_MutableQuery":
        self._op = "select"
        self._columns = columns
        return self

    def insert(self, row: dict) -> "_MutableQuery":
        self._op = "insert"
        self._payload = row
        return self

    def update(self, row: dict) -> "_MutableQuery":
        self._op = "update"
        self._payload = row
        return self

    def delete(self) -> "_MutableQuery":
        self._op = "delete"
        return self

    def upsert(self, row: dict, on_conflict: str = "store_key") -> "_MutableQuery":
        self._op = "upsert"
        self._payload = row
        self._conflict = on_conflict
        return self

    def eq(self, column: str, value: object) -> "_MutableQuery":
        self._filters.append((column, value))
        return self

    def range(self, start: int, end: int) -> "_MutableQuery":
        return self

    def execute(self) -> SimpleNamespace:
        payload = None if self._payload is None else copy.deepcopy(self._payload)
        self.client.calls.append(
            {
                "op": self._op,
                "table": self.table,
                "columns": self._columns,
                "payload": payload,
                "filters": list(self._filters),
                "on_conflict": self._conflict,
            }
        )
        rows = self.client.tables.setdefault(self.table, [])
        if self._op == "select":
            return SimpleNamespace(data=copy.deepcopy(rows), count=len(rows))
        if self._op in {"update", "delete"} and not self._filters:
            raise RuntimeError(f"Refusing to {self._op} {self.table} without filters")
        if self._op == "insert":
            self.client.inserts_seen += 1
            if self.client.fail_insert_on == self.client.inserts_seen:
                raise self.client.fail_insert_error
            stored = copy.deepcopy(self._payload)
            rows.append(stored)
            return SimpleNamespace(data=[copy.deepcopy(stored)], count=1)
        if self._op == "delete":
            kept = []
            for row in rows:
                if all(row.get(column) == value for column, value in self._filters):
                    continue
                kept.append(row)
            self.client.tables[self.table] = kept
            return SimpleNamespace(data=[], count=0)
        if self._op == "update":
            changed = []
            for row in rows:
                if all(row.get(column) == value for column, value in self._filters):
                    row.update(copy.deepcopy(self._payload))
                    changed.append(row)
            return SimpleNamespace(data=copy.deepcopy(changed), count=len(changed))
        keys = [part.strip() for part in str(self._conflict or "").split(",") if part.strip()]
        matched = False
        for row in rows:
            if keys and all(row.get(key) == payload.get(key) for key in keys):
                row.update(copy.deepcopy(payload))
                matched = True
        if not matched:
            rows.append(copy.deepcopy(payload))
        return SimpleNamespace(data=[], count=1)


class _MutableClient:
    def __init__(self, tables: dict, *, fail_insert_on: int | None = None) -> None:
        self.tables = copy.deepcopy(tables)
        self.calls: list[dict] = []
        self.inserts_seen = 0
        self.fail_insert_on = fail_insert_on
        self.fail_insert_error = RuntimeError(
            "23505: duplicate key value violates unique constraint diagnostic_pods_serial_lower_idx"
        )

    def table(self, name: str) -> _MutableQuery:
        return _MutableQuery(self, name)


def _store() -> dict:
    return {
        "diagnostic_pods": [
            {
                "id": "pod-b",
                "name": "Pod 10",
                "serial_number": "SN-10",
                "notes": "rear",
                "status": "spare",
                "created_at": "2026-01-01T00:00:00+00:00",
                "updated_at": "2026-01-01T00:00:00+00:00",
            },
            {
                "id": "pod-a",
                "name": "Pod 2",
                "serial_number": "SN-2",
                "notes": "",
                "status": "in_service",
                "created_at": "2026-01-01T00:00:00+00:00",
                "updated_at": "2026-01-01T00:00:00+00:00",
            },
        ],
        "diagnostic_pod_techs": [
            {"id": "zoe", "name": "Zoe Adams", "role": "technician", "created_at": "t", "updated_at": "t"},
            {"id": "ann", "name": "Ann Abe", "role": "technician", "created_at": "t", "updated_at": "t"},
            {"id": "dale", "name": "Dale Potts", "role": "advisor", "created_at": "t", "updated_at": "t"},
        ],
        "diagnostic_pod_assignments": [
            {"pod_id": "pod-a", "tech_id": "zoe", "position": 0},
            {"pod_id": "pod-a", "tech_id": "dale", "position": 1},
            {"pod_id": "pod-b", "tech_id": "ann", "position": 0},
        ],
    }


def _ops(client: _MutableClient, op: str, table: str | None = None) -> list[dict]:
    return [
        call
        for call in client.calls
        if call["op"] == op and (table is None or call["table"] == table)
    ]


class WriteTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = _MutableClient(_store())
        self._now = mock.patch("jarvis.diagnostic_pods_write._now", return_value=_NOW)
        self._now.start()

    def tearDown(self) -> None:
        self._now.stop()

    def _perform(self, method: str, path: str, body: dict | None = None, client: _MutableClient | None = None):
        return perform_diagnostic_pods_write(method, path, body or {}, client or self.client)

    def _assert_pod_tables_only(self) -> None:
        tables = {call["table"] for call in self.client.calls}
        self.assertTrue(tables <= _POD_TABLES)

    def test_routes(self) -> None:
        self.assertIsNone(match_diagnostic_pods_write("GET", "/v1/pods"))
        self.assertIsNone(match_diagnostic_pods_write("POST", "/v1/snapshot"))
        self.assertIsNone(match_diagnostic_pods_write("PUT", "/v1/pods"))
        self.assertIsNone(match_diagnostic_pods_write("PUT", "/v1/pods/people/assignments"))
        self.assertEqual(match_diagnostic_pods_write("POST", "/v1/pods/"), ("create_pod", None))
        self.assertEqual(match_diagnostic_pods_write("POST", "/v1/pods/people"), ("create_person", None))
        self.assertEqual(
            match_diagnostic_pods_write("PUT", "/v1/pods/pod-a/assignments"),
            ("pod_assignments", "pod-a"),
        )
        self.assertEqual(
            match_diagnostic_pods_write("PUT", "/v1/pods/people/Ann%20Abe/assignments"),
            ("person_assignments", "Ann Abe"),
        )
        self.assertIsNone(perform_diagnostic_pods_write("GET", "/v1/pods", {}, self.client))
        self.assertEqual(self.client.calls, [])

    def test_create_pod_stores_hub_columns_and_sorts_names(self) -> None:
        status, body = self._perform(
            "POST",
            "/v1/pods",
            {
                "name": "  Pod   3 ",
                "serial": "  SN-3 ",
                "notes": "  front \n lane  ",
                "status": "Out for repair",
                "technician_ids": ["ZOE ADAMS", "ann"],
                "advisor_ids": ["Dale Potts"],
            },
        )
        self.assertEqual(status, 201)
        self._assert_pod_tables_only()
        inserts = _ops(self.client, "insert", "diagnostic_pods")
        self.assertEqual(len(inserts), 1)
        pod_row = inserts[0]["payload"]
        self.assertEqual(
            set(pod_row),
            {"id", "name", "serial_number", "notes", "status", "created_at", "updated_at"},
        )
        self.assertEqual(pod_row["name"], "Pod 3")
        self.assertEqual(pod_row["serial_number"], "SN-3")
        self.assertEqual(pod_row["notes"], "front \n lane")
        self.assertEqual(pod_row["status"], "repair")
        self.assertEqual(pod_row["created_at"], _NOW)
        self.assertEqual(pod_row["updated_at"], _NOW)
        assignments = _ops(self.client, "insert", "diagnostic_pod_assignments")
        self.assertEqual(
            [row["payload"] for row in assignments],
            [
                {"pod_id": pod_row["id"], "tech_id": "zoe", "position": 0},
                {"pod_id": pod_row["id"], "tech_id": "ann", "position": 1},
                {"pod_id": pod_row["id"], "tech_id": "dale", "position": 2},
            ],
        )
        self.assertEqual(_ops(self.client, "delete"), [])
        self.assertEqual(_ops(self.client, "update"), [])
        self.assertEqual([pod["name"] for pod in body["pods"]], ["Pod 2", "Pod 3", "Pod 10"])
        created = body["pod"]
        self.assertEqual(created["name"], "Pod 3")
        self.assertEqual(created["number"], "Pod 3")
        self.assertEqual(created["serial"], "SN-3")
        self.assertEqual(created["status"], "repair")
        self.assertEqual([person["name"] for person in created["technicians"]], ["Ann Abe", "Zoe Adams"])
        self.assertEqual([person["name"] for person in created["advisors"]], ["Dale Potts"])
        self.assertEqual(
            set(body) - {"pod"},
            {"pods", "technicians", "advisors", "counts", "generated_at"},
        )
        self.assertEqual(
            set(body["counts"]),
            {"pods", "technicians", "advisors", "assigned", "unassigned"},
        )
        zoe = next(person for person in body["technicians"] if person["id"] == "zoe")
        self.assertEqual([pod["serial"] for pod in zoe["assigned_pods"]], ["SN-2", "SN-3"])
        self.assertEqual([person["name"] for person in body["technicians"]], ["Ann Abe", "Zoe Adams"])
        self.assertEqual([person["name"] for person in body["advisors"]], ["Dale Potts"])

    def test_create_pod_rejects_duplicates_and_bad_input_without_writing(self) -> None:
        before = copy.deepcopy(self.client.tables)
        cases = [
            ({"name": "  Pod   2 "}, 409, "duplicate_name", "Pod 2 is already on the list."),
            ({"name": "Pod 4", "serial": "  sn-2 "}, 409, "duplicate_serial", "Serial sn-2 is already on Pod 2."),
            ({"name": "Pod 4", "status": "nope"}, 400, "invalid", "Choose a status: in service, spare, out for repair, or retired."),
            ({"name": ""}, 400, "invalid", "Enter a pod name."),
            ({}, 400, "invalid", "Enter a pod name."),
            ({"name": "P" * 121}, 400, "invalid", "Pod name must be 120 characters or fewer."),
            ({"name": "Pod 4", "serial": "S" * 121}, 400, "invalid", "Serial / device ID must be 120 characters or fewer."),
            ({"name": "Pod 4", "notes": "n" * 2001}, 400, "invalid", "Notes must be 2000 characters or fewer."),
            ({"name": "Pod 4", "serialNumber": "SN"}, 400, "invalid", "Unknown field: serialNumber."),
            ({"name": "Pod 4", "number": "Other"}, 400, "invalid", "Send the pod name once."),
            ({"name": "Pod 4", "serial": "A", "serial_number": "B"}, 400, "invalid", "Send serial once."),
            ({"name": "Pod 4", "technician_ids": ["ann"]}, 400, "invalid", "Send technician_ids and advisor_ids, or person_ids."),
            ({"name": "Pod 4", "technician_ids": ["missing"], "advisor_ids": []}, 404, "not_found", "That person is no longer on the list."),
            ({"name": "Pod 4", "person_ids": [1]}, 400, "invalid", "person_ids must be a list of ids."),
        ]
        for body, code, error, detail in cases:
            self.client = _MutableClient(_store())
            status, payload = self._perform("POST", "/v1/pods", body)
            self.assertEqual(status, code, body)
            self.assertEqual(payload["error"], error, body)
            self.assertEqual(payload["detail"], detail, body)
            self.assertEqual(_ops(self.client, "insert"), [], body)
            self.assertEqual(_ops(self.client, "delete"), [], body)
            self.assertEqual(_ops(self.client, "update"), [], body)
            self.assertEqual(_ops(self.client, "upsert"), [], body)
            self.assertEqual(self.client.tables, before, body)

    def test_blank_serial_can_repeat_and_number_alias_works(self) -> None:
        status, first = self._perform("POST", "/v1/pods", {"number": "Pod 4", "serial": "", "status": ""})
        self.assertEqual(status, 201)
        self.assertEqual(first["pod"]["serial"], "")
        self.assertEqual(first["pod"]["status"], "in_service")
        self.assertIsNone(_ops(self.client, "insert", "diagnostic_pods")[0]["payload"]["serial_number"])
        status, second = self._perform("POST", "/v1/pods", {"name": "Pod 5"})
        self.assertEqual(status, 201)
        self.assertEqual(second["pod"]["serial"], "")
        self.assertEqual([pod["name"] for pod in second["pods"]], ["Pod 2", "Pod 4", "Pod 5", "Pod 10"])

    def test_duplicate_constraint_rolls_back(self) -> None:
        self.client.fail_insert_on = 1
        status, body = self._perform("POST", "/v1/pods", {"name": "Pod 4", "serial": "NEW"})
        self.assertEqual(status, 409)
        self.assertEqual(body["error"], "duplicate_serial")
        self.assertEqual(body["detail"], "That serial is already on the list.")
        self.assertEqual([row["id"] for row in self.client.tables["diagnostic_pods"]], ["pod-b", "pod-a"])

    def test_add_person_as_technician_or_advisor(self) -> None:
        status, body = self._perform(
            "POST",
            "/v1/pods/people",
            {"name": "  Bea   Carter ", "role": "TECHNICIAN"},
        )
        self.assertEqual(status, 201)
        self._assert_pod_tables_only()
        inserted = _ops(self.client, "insert", "diagnostic_pod_techs")
        self.assertEqual(len(inserted), 1)
        row = inserted[0]["payload"]
        self.assertEqual(set(row), {"id", "name", "role", "created_at", "updated_at"})
        self.assertEqual(row["name"], "Bea Carter")
        self.assertEqual(row["role"], "technician")
        self.assertEqual(body["person"]["role"], "technician")
        self.assertEqual(body["person"]["pods"], [])
        self.assertEqual(body["person"]["assigned_pods"], [])
        self.assertEqual(
            [person["name"] for person in body["technicians"]],
            ["Ann Abe", "Zoe Adams", "Bea Carter"],
        )
        self.assertEqual(_ops(self.client, "insert", "diagnostic_pods"), [])
        self.assertEqual(_ops(self.client, "insert", "diagnostic_pod_assignments"), [])

        status, body = self._perform(
            "POST",
            "/v1/pods/people",
            {"name": "Amy Adams", "role": "Service Advisor"},
        )
        self.assertEqual(status, 201)
        stored = _ops(self.client, "insert", "diagnostic_pod_techs")[-1]["payload"]
        self.assertEqual(stored["role"], "advisor")
        self.assertEqual(body["person"]["role"], "advisor")
        self.assertEqual([person["name"] for person in body["advisors"]], ["Amy Adams", "Dale Potts"])
        self.assertNotIn("Amy Adams", [person["name"] for person in body["technicians"]])

    def test_add_person_rejects_duplicates_and_bad_roles(self) -> None:
        before = copy.deepcopy(self.client.tables)
        cases = [
            ({}, 400, "invalid", "Choose technician or service advisor."),
            ({"role": "manager", "name": "Pat"}, 400, "invalid", "Choose technician or service advisor."),
            ({"role": "technician"}, 400, "invalid", "Enter a technician name."),
            ({"role": "advisor", "name": " "}, 400, "invalid", "Enter a service advisor name."),
            ({"role": "advisor", "name": "A" * 121}, 400, "invalid", "Service advisor name must be 120 characters or fewer."),
            ({"role": "technician", "name": "Zoe Adams"}, 409, "duplicate_name", "Zoe Adams is already on the list."),
            ({"role": "technician", "name": "dale potts"}, 409, "duplicate_name", "dale potts is already on the service advisor list."),
            ({"role": "advisor", "name": "Ann Abe"}, 409, "duplicate_name", "Ann Abe is already on the technician list."),
            ({"role": "technician", "name": "Pat", "pods": []}, 400, "invalid", "Unknown field: pods."),
        ]
        for body, code, error, detail in cases:
            self.client = _MutableClient(_store())
            status, payload = self._perform("POST", "/v1/pods/people", body)
            self.assertEqual((status, payload["error"], payload["detail"]), (code, error, detail), body)
            self.assertEqual(_ops(self.client, "insert"), [], body)
            self.assertEqual(self.client.tables, before, body)

    def test_replace_pod_assignments_like_fixed_ops_hub(self) -> None:
        status, body = self._perform(
            "PUT",
            "/v1/pods/pod-a/assignments",
            {"technician_ids": ["zoe", "ann"], "advisor_ids": ["dale"]},
        )
        self.assertEqual(status, 200)
        self._assert_pod_tables_only()
        self.assertEqual(_ops(self.client, "delete"), [])
        upserts = _ops(self.client, "upsert", "diagnostic_pod_assignments")
        self.assertEqual(
            [call["payload"] for call in upserts],
            [
                {"pod_id": "pod-a", "tech_id": "ann", "position": 1},
                {"pod_id": "pod-a", "tech_id": "dale", "position": 2},
            ],
        )
        self.assertEqual(upserts[0]["on_conflict"], "pod_id,tech_id")
        updates = _ops(self.client, "update", "diagnostic_pods")
        self.assertEqual(len(updates), 1)
        self.assertEqual(updates[0]["payload"], {"updated_at": _NOW})
        self.assertEqual(updates[0]["filters"], [("id", "pod-a")])
        pod = body["pod"]
        self.assertEqual([person["name"] for person in pod["technicians"]], ["Ann Abe", "Zoe Adams"])
        self.assertEqual([person["name"] for person in pod["advisors"]], ["Dale Potts"])
        other = next(item for item in body["pods"] if item["id"] == "pod-b")
        self.assertEqual([person["name"] for person in other["technicians"]], ["Ann Abe"])
        ann_on_b = [
            row
            for row in self.client.tables["diagnostic_pod_assignments"]
            if row["pod_id"] == "pod-b"
        ]
        self.assertEqual(ann_on_b, [{"pod_id": "pod-b", "tech_id": "ann", "position": 0}])

    def test_empty_assignment_lists_unassign_only_that_pod(self) -> None:
        status, body = self._perform(
            "PUT",
            "/v1/pods/Pod%202/assignments",
            {"person_ids": []},
        )
        self.assertEqual(status, 200)
        self.assertEqual(body["pod"]["technicians"], [])
        self.assertEqual(body["pod"]["advisors"], [])
        deletes = _ops(self.client, "delete", "diagnostic_pod_assignments")
        self.assertEqual(
            sorted(call["filters"] for call in deletes),
            sorted([[("pod_id", "pod-a"), ("tech_id", "dale")], [("pod_id", "pod-a"), ("tech_id", "zoe")]]),
        )
        for call in deletes:
            self.assertEqual(len(call["filters"]), 2)
        self.assertEqual(
            self.client.tables["diagnostic_pod_assignments"],
            [{"pod_id": "pod-b", "tech_id": "ann", "position": 0}],
        )
        pod_b = next(row for row in self.client.tables["diagnostic_pods"] if row["id"] == "pod-b")
        self.assertEqual(pod_b["updated_at"], "2026-01-01T00:00:00+00:00")

    def test_unchanged_assignment_does_not_write(self) -> None:
        status, _body = self._perform(
            "PUT",
            "/v1/pods/pod-a/assignments",
            {"technician_ids": ["zoe"], "advisor_ids": ["dale"]},
        )
        self.assertEqual(status, 200)
        self.assertEqual(_ops(self.client, "delete"), [])
        self.assertEqual(_ops(self.client, "upsert"), [])
        self.assertEqual(_ops(self.client, "update"), [])
        self.assertEqual(_ops(self.client, "insert"), [])

    def test_missing_pod_or_person_does_not_write(self) -> None:
        before = copy.deepcopy(self.client.tables)
        status, body = self._perform(
            "PUT",
            "/v1/pods/missing/assignments",
            {"technician_ids": [], "advisor_ids": []},
        )
        self.assertEqual(status, 404)
        self.assertEqual(body["detail"], "That pod is no longer on the list.")
        self.assertEqual(_ops(self.client, "delete"), [])
        self.assertEqual(self.client.tables, before)

        self.client = _MutableClient(_store())
        status, body = self._perform(
            "PUT",
            "/v1/pods/pod-a/assignments",
            {"person_ids": ["nobody"]},
        )
        self.assertEqual(status, 404)
        self.assertEqual(body["detail"], "That person is no longer on the list.")
        self.assertEqual(_ops(self.client, "delete"), [])
        self.assertEqual(_ops(self.client, "upsert"), [])

    def test_replace_pods_for_one_person_leaves_other_people(self) -> None:
        status, body = self._perform(
            "PUT",
            "/v1/pods/people/Ann%20Abe/assignments",
            {"pod_ids": ["Pod 2", "pod-b"]},
        )
        self.assertEqual(status, 200)
        self._assert_pod_tables_only()
        self.assertEqual(body["person"]["name"], "Ann Abe")
        self.assertEqual(body["person"]["role"], "technician")
        self.assertEqual(body["person"]["pods"], ["Pod 2", "Pod 10"])
        self.assertEqual([pod["serial"] for pod in body["person"]["assigned_pods"]], ["SN-2", "SN-10"])
        self.assertEqual(body["person"]["assigned_pods"][1]["status"], "spare")
        self.assertEqual(body["person"]["assigned_pods"][1]["notes"], "rear")
        pod_a = next(pod for pod in body["pods"] if pod["id"] == "pod-a")
        self.assertEqual(
            [person["name"] for person in pod_a["technicians"]],
            ["Ann Abe", "Zoe Adams"],
        )
        self.assertEqual([person["name"] for person in pod_a["advisors"]], ["Dale Potts"])
        self.assertEqual(_ops(self.client, "delete"), [])

        status, body = self._perform(
            "PUT",
            "/v1/pods/people/ann/assignments",
            {"pod_ids": []},
        )
        self.assertEqual(status, 200)
        self.assertEqual(body["person"]["pods"], [])
        deletes = _ops(self.client, "delete", "diagnostic_pod_assignments")
        self.assertEqual(
            [call["filters"] for call in deletes],
            [
                [("pod_id", "pod-b"), ("tech_id", "ann")],
                [("pod_id", "pod-a"), ("tech_id", "ann")],
            ],
        )
        remaining = self.client.tables["diagnostic_pod_assignments"]
        self.assertIn({"pod_id": "pod-a", "tech_id": "zoe", "position": 0}, remaining)
        self.assertIn({"pod_id": "pod-a", "tech_id": "dale", "position": 1}, remaining)
        self.assertNotIn("ann", [row["tech_id"] for row in remaining])

    def test_person_assignment_unknown_pod_does_not_write(self) -> None:
        before = copy.deepcopy(self.client.tables)
        status, body = self._perform(
            "PUT",
            "/v1/pods/people/ann/assignments",
            {"pod_ids": ["pod-b", "missing"]},
        )
        self.assertEqual(status, 404)
        self.assertEqual(body["detail"], "That pod is no longer on the list.")
        self.assertEqual(_ops(self.client, "delete"), [])
        self.assertEqual(_ops(self.client, "upsert"), [])
        self.assertEqual(_ops(self.client, "update"), [])
        self.assertEqual(self.client.tables, before)

        self.client = _MutableClient(_store())
        status, body = self._perform("PUT", "/v1/pods/people/ann/assignments", {})
        self.assertEqual(status, 400)
        self.assertEqual(body["detail"], "Send pod_ids.")
        self.assertEqual(self.client.calls, [])

    def test_mdp_serial_is_stored_like_existing_rows(self) -> None:
        status, body = self._perform(
            "POST",
            "/v1/pods",
            {"name": "Label pod", "serial": "  mdp - 536356 "},
        )
        self.assertEqual(status, 201)
        stored = _ops(self.client, "insert", "diagnostic_pods")[0]["payload"]["serial_number"]
        self.assertEqual(stored, "MDP536356")
        self.assertEqual(body["pod"]["serial"], "MDP536356")

        self.client = _MutableClient(
            {
                "diagnostic_pods": [
                    {
                        "id": "marvin",
                        "name": "Marvin",
                        "serial_number": "MDP536374",
                        "notes": "",
                        "status": "in_service",
                    }
                ],
                "diagnostic_pod_techs": [],
                "diagnostic_pod_assignments": [],
            }
        )
        status, body = self._perform("POST", "/v1/pods", {"name": "Other", "serial": "MDP-536374"})
        self.assertEqual(status, 409)
        self.assertEqual(body["error"], "duplicate_serial")
        self.assertEqual(body["detail"], "Serial MDP536374 is already on Marvin.")
        self.assertEqual(_ops(self.client, "insert"), [])


def _lookup_store() -> dict:
    return {
        "diagnostic_pods": [
            {
                "id": "marvin",
                "name": "Marvin",
                "serial_number": "MDP536374",
                "notes": "bay 3",
                "status": "in_service",
            },
            {
                "id": "dale-pod",
                "name": "Dale",
                "serial_number": "MDP00075",
                "notes": "",
                "status": "spare",
            },
            {
                "id": "hyphen",
                "name": "Hyphen copy",
                "serial_number": "MDP-111",
                "notes": "",
                "status": "in_service",
            },
            {
                "id": "plain",
                "name": "Plain copy",
                "serial_number": "MDP111",
                "notes": "",
                "status": "in_service",
            },
            {
                "id": "witech",
                "name": "WiTech 1",
                "serial_number": "SN-2",
                "notes": "front",
                "status": "in_service",
            },
        ],
        "diagnostic_pod_techs": [
            {"id": "ann", "name": "Ann Abe", "role": "technician"},
            {"id": "zoe", "name": "Zoe Adams", "role": "technician"},
            {"id": "dale", "name": "Dale Potts", "role": "advisor"},
        ],
        "diagnostic_pod_assignments": [
            {"pod_id": "marvin", "tech_id": "zoe", "position": 0},
            {"pod_id": "marvin", "tech_id": "ann", "position": 1},
            {"pod_id": "marvin", "tech_id": "dale", "position": 2},
        ],
    }


class SerialLookupTests(unittest.TestCase):
    def test_match_key_ignores_case_spaces_and_hyphen(self) -> None:
        self.assertEqual(serial_match_key("MDP-536356"), "MDP536356")
        self.assertEqual(serial_match_key("mdp536356"), "MDP536356")
        self.assertEqual(serial_match_key("  MDP - 536356 "), "MDP536356")
        self.assertEqual(serial_match_key("MDP00075"), serial_match_key("mdp-00075"))
        self.assertNotEqual(serial_match_key("MDP00075"), serial_match_key("MDP-75"))
        self.assertEqual(serial_match_key("  SN-2 "), "sn-2")
        self.assertNotEqual(serial_match_key("SN 2"), serial_match_key("SN2"))

    def test_lookup_returns_pod_and_assigned_people(self) -> None:
        client = _MutableClient(_lookup_store())
        queries = ("MDP-536374", "mdp536374", "MDP 536374", "  mdp - 536374 ")
        for query in queries:
            client.calls.clear()
            status, body = lookup_diagnostic_pod_http(query, client)
            self.assertEqual(status, 200, query)
            self.assertEqual(body["serial"], "MDP536374")
            self.assertEqual(body["pod"]["id"], "marvin")
            self.assertEqual(body["pod"]["name"], "Marvin")
            self.assertEqual(body["pod"]["number"], "Marvin")
            self.assertEqual(body["pod"]["serial"], "MDP536374")
            self.assertEqual(body["pod"]["notes"], "bay 3")
            self.assertEqual(body["pod"]["status"], "in_service")
            self.assertEqual([person["name"] for person in body["pod"]["technicians"]], ["Ann Abe", "Zoe Adams"])
            self.assertEqual([person["name"] for person in body["pod"]["advisors"]], ["Dale Potts"])
            self.assertEqual(body["pods"], [body["pod"]])
            self.assertEqual(_ops(client, "insert") + _ops(client, "update") + _ops(client, "delete"), [])

    def test_lookup_keeps_leading_zeros_and_other_serials(self) -> None:
        client = _MutableClient(_lookup_store())
        status, body = lookup_diagnostic_pod_http("MDP-00075", client)
        self.assertEqual(status, 200)
        self.assertEqual(body["pod"]["id"], "dale-pod")
        self.assertEqual(body["pod"]["serial"], "MDP00075")
        self.assertEqual(body["pod"]["status"], "spare")

        status, body = lookup_diagnostic_pod_http("MDP-75", client)
        self.assertEqual(status, 404)
        self.assertEqual(body["serial"], "MDP75")
        self.assertEqual(body["detail"], "No pod with serial MDP75.")

        status, body = lookup_diagnostic_pod_http("  sn-2 ", client)
        self.assertEqual(status, 200)
        self.assertEqual(body["pod"]["id"], "witech")
        self.assertEqual(body["pod"]["notes"], "front")
        self.assertEqual(body["serial"], "sn-2")

    def test_lookup_returns_every_pod_when_hyphen_and_plain_both_exist(self) -> None:
        client = _MutableClient(_lookup_store())
        status, body = lookup_diagnostic_pod_http("mdp-111", client)
        self.assertEqual(status, 200)
        self.assertIsNone(body["pod"])
        self.assertEqual([pod["id"] for pod in body["pods"]], ["hyphen", "plain"])

    def test_lookup_rejects_a_blank_serial_without_reading(self) -> None:
        client = _MutableClient(_lookup_store())
        status, body = lookup_diagnostic_pod_http("   ", client)
        self.assertEqual(status, 400)
        self.assertEqual(body["detail"], "Enter a serial.")
        self.assertEqual(client.calls, [])


class HttpRouteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        try:
            from mobile_api.simple_server import MobileAPIHandler
        except ImportError as exc:
            raise unittest.SkipTest(f"mobile API dependencies are not installed: {exc}") from exc

        class QuietHandler(MobileAPIHandler):
            def log_message(self, fmt: str, *args) -> None:
                return

        cls.calls: list[tuple] = []
        cls.response = (201, {"saved": True})
        cls.server = None
        cls.addClassCleanup(cls._stop_server)
        cls.key_patch = mock.patch("mobile_api.simple_server.API_KEY", "test-mobile-key")
        cls.key_patch.start()
        cls.addClassCleanup(cls.key_patch.stop)
        cls.perform_patch = mock.patch(
            "mobile_api.simple_server.perform_diagnostic_pods_write",
            side_effect=cls._perform,
        )
        cls.perform_patch.start()
        cls.addClassCleanup(cls.perform_patch.stop)
        cls.pods_patch = mock.patch(
            "mobile_api.simple_server.diagnostic_pods_http_payload",
            return_value=(200, {"marker": "pods"}),
        )
        cls.pods_mock = cls.pods_patch.start()
        cls.addClassCleanup(cls.pods_patch.stop)
        cls.snapshot_patch = mock.patch(
            "mobile_api.simple_server.build_mobile_snapshot",
            return_value={"marker": "snapshot"},
        )
        cls.snapshot_mock = cls.snapshot_patch.start()
        cls.addClassCleanup(cls.snapshot_patch.stop)
        cls.lookup_patch = mock.patch(
            "mobile_api.simple_server.lookup_diagnostic_pod_http",
            return_value=(200, {"serial": "MDP536356", "pod": {"id": "x"}, "pods": [{"id": "x"}]}),
        )
        cls.lookup_mock = cls.lookup_patch.start()
        cls.addClassCleanup(cls.lookup_patch.stop)
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), QuietHandler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def _stop_server(cls) -> None:
        server = cls.server
        if server is None:
            return
        server.shutdown()
        server.server_close()

    @staticmethod
    def _perform(method: str, path: str, body: dict, client: object = None) -> tuple[int, dict]:
        HttpRouteTests.calls.append((method, path, body))
        return HttpRouteTests.response

    def setUp(self) -> None:
        HttpRouteTests.calls.clear()
        HttpRouteTests.response = (201, {"saved": True})
        self.pods_mock.return_value = (200, {"marker": "pods"})
        self.snapshot_mock.reset_mock()
        self.lookup_mock.reset_mock()

    def _request(
        self,
        method: str,
        path: str,
        body: dict | None = None,
        *,
        key: str | None = "test-mobile-key",
        raw: str | None = None,
    ) -> tuple[int, dict, str]:
        conn = HTTPConnection("127.0.0.1", self.port, timeout=5)
        headers = {}
        if key is not None:
            headers["X-API-Key"] = key
        data = None
        if raw is not None:
            data = raw
            headers["Content-Type"] = "application/json"
        elif body is not None:
            data = json.dumps(body)
            headers["Content-Type"] = "application/json"
        conn.request(method, path, body=data, headers=headers)
        response = conn.getresponse()
        allow = response.getheader("Access-Control-Allow-Methods") or ""
        payload = json.loads(response.read().decode("utf-8"))
        conn.close()
        return response.status, payload, allow

    def test_auth_and_routes(self) -> None:
        status, body, _allow = self._request("POST", "/v1/pods", {"name": "Pod 4"}, key=None)
        self.assertEqual(status, 401)
        self.assertEqual(body["detail"], "Invalid API key")
        self.assertEqual(self.calls, [])

        status, body, _allow = self._request("PUT", "/v1/pods/pod-a/assignments", {"person_ids": []}, key="wrong")
        self.assertEqual(status, 401)
        self.assertEqual(self.calls, [])

        status, body, _allow = self._request("POST", "/v1/pods", raw="[")
        self.assertEqual(status, 400)
        self.assertEqual(body["error"], "invalid_json")
        self.assertEqual(self.calls, [])

        status, body, _allow = self._request("POST", "/v1/pods", {"name": "Pod 4"})
        self.assertEqual(status, 201)
        self.assertEqual(body, {"saved": True})
        self.assertEqual(self.calls, [("POST", "/v1/pods", {"name": "Pod 4"})])

        self.calls.clear()
        status, body, _allow = self._request(
            "POST",
            "/v1/pods/people",
            {"name": "Ann Abe", "role": "technician"},
        )
        self.assertEqual(status, 201)
        self.assertEqual(self.calls[0][0:2], ("POST", "/v1/pods/people"))

        self.calls.clear()
        HttpRouteTests.response = (200, {"saved": "assignments"})
        status, body, _allow = self._request(
            "PUT",
            "/v1/pods/pod-a/assignments",
            {"technician_ids": ["ann"], "advisor_ids": []},
        )
        self.assertEqual(status, 200)
        self.assertEqual(body, {"saved": "assignments"})
        self.assertEqual(self.calls[0][1], "/v1/pods/pod-a/assignments")

        self.calls.clear()
        status, _body, _allow = self._request(
            "PUT",
            "/v1/pods/people/ann/assignments",
            {"pod_ids": []},
        )
        self.assertEqual(status, 200)
        self.assertEqual(self.calls[0][1], "/v1/pods/people/ann/assignments")

        self.calls.clear()
        status, body, allow = self._request("OPTIONS", "/v1/pods", key=None)
        self.assertEqual(status, 200)
        self.assertIn("PUT", allow)
        self.assertEqual(self.calls, [])

        status, body, _allow = self._request("GET", "/v1/pods")
        self.assertEqual(status, 200)
        self.assertEqual(body, {"marker": "pods"})
        self.assertEqual(self.calls, [])

        self.pods_mock.return_value = (503, {"error": "fixed_ops_not_configured"})
        status, body, _allow = self._request("GET", "/v1/pods")
        self.assertEqual(status, 503)
        self.assertEqual(body["error"], "fixed_ops_not_configured")

        status, body, _allow = self._request("GET", "/v1/snapshot")
        self.assertEqual(status, 200)
        self.assertEqual(body, {"marker": "snapshot"})
        self.assertEqual(self.snapshot_mock.call_count, 1)

        self.snapshot_mock.reset_mock()
        status, _body, _allow = self._request("GET", "/v1/snapshot", key=None)
        self.assertEqual(status, 401)
        self.assertEqual(self.snapshot_mock.call_count, 0)

        status, body, _allow = self._request("PUT", "/v1/snapshot", {})
        self.assertEqual(status, 404)
        self.assertEqual(body["detail"], "Not found")
        self.assertEqual(self.calls, [])

    def test_serial_lookup_route(self) -> None:
        status, _body, _allow = self._request("GET", "/v1/pods/lookup?serial=MDP-536356", key=None)
        self.assertEqual(status, 401)
        self.lookup_mock.assert_not_called()

        status, body, _allow = self._request("GET", "/v1/pods/lookup?serial=MDP-536356")
        self.assertEqual(status, 200)
        self.assertEqual(body["serial"], "MDP536356")
        self.lookup_mock.assert_called_with("MDP-536356")

        self.lookup_mock.reset_mock()
        status, _body, _allow = self._request("GET", "/v1/pods/lookup/MDP-536356")
        self.assertEqual(status, 200)
        self.lookup_mock.assert_called_with("MDP-536356")

        self.lookup_mock.reset_mock()
        status, _body, _allow = self._request("GET", "/v1/pods/lookup/mdp%20536356")
        self.assertEqual(status, 200)
        self.lookup_mock.assert_called_with("mdp 536356")


if __name__ == "__main__":
    unittest.main()
