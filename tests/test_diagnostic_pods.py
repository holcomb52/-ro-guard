"""Shape diagnostic pod rows without a database.

Run from the repo root:

    python tests/test_diagnostic_pods.py
"""

from __future__ import annotations

import os
import sys
import unittest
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
    shape_diagnostic_pods,
)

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
        {"id": "p10", "name": "Pod 10", "serial_number": "S10", "notes": "spare unit"},
        {"id": "p2", "name": "Pod 2", "serial_number": "  S2  ", "notes": None},
        {"id": "p1", "name": "WiTech 1", "serial_number": None, "notes": "front"},
        {"id": "p3", "name": "Pod 3", "serial": "", "notes": ""},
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
        unassigned = next(person for person in payload["technicians"] if person["id"] == "t5")
        self.assertEqual(unassigned["pods"], [])

        self.assertEqual(
            payload["counts"],
            {"pods": 4, "technicians": 7, "advisors": 2, "assigned": 3, "unassigned": 1},
        )
        self.assertEqual(payload["generated_at"], "2026-12-18T00:00:00+00:00")
        for pod in payload["pods"]:
            self.assertNotIn("_sort", pod)
            self.assertEqual(
                set(pod),
                {"id", "name", "number", "serial", "notes", "technicians", "advisors"},
            )

    def test_distinct_number_and_last_comma_first(self) -> None:
        payload = shape_diagnostic_pods(
            [
                {"id": "b", "name": "Bay", "number": 10, "serial_number": "X"},
                {"id": "a", "name": "Bay", "number": 2, "serial_number": "Y"},
            ],
            [{"id": "p", "name": "nguyen,  LINH", "role": "advisor"}],
            [{"pod_id": "a", "tech_id": "p"}],
            generated_at="t",
        )
        self.assertEqual([pod["id"] for pod in payload["pods"]], ["a", "b"])
        self.assertEqual(payload["pods"][0]["number"], "2")
        self.assertEqual(payload["advisors"][0]["name"], "nguyen, LINH")
        self.assertEqual(payload["advisors"][0]["pods"], ["Bay"])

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


if __name__ == "__main__":
    unittest.main()
