"""Read-only Fixed Ops Hub payroll snapshot for Ops Command mobile."""

from __future__ import annotations

from typing import Any

from jarvis.supabase_client import get_fixed_ops_client


def _latest_run(client, table: str, pay_period: str | None) -> dict | None:
    cols = "id,pay_period,status,snapshot,grand_total,completed_at,updated_at"
    if table == "tech_payroll_runs":
        cols = "id,pay_period,status,snapshot,grand_total,grand_hours,completed_at,updated_at"
    query = (
        client.table(table)
        .select(cols)
        .order("updated_at", desc=True)
        .limit(25)
    )
    if pay_period:
        query = query.eq("pay_period", pay_period)
    result = query.execute()
    rows = result.data or []
    if not rows and pay_period:
        result = (
            client.table(table)
            .select(cols)
            .order("updated_at", desc=True)
            .limit(1)
            .execute()
        )
        rows = result.data or []
    return rows[0] if rows else None


def _period_options(client, table: str, limit: int = 12) -> list[dict[str, str]]:
    try:
        result = (
            client.table(table)
            .select("pay_period,updated_at")
            .order("updated_at", desc=True)
            .limit(limit)
            .execute()
        )
    except Exception:
        return []
    seen: set[str] = set()
    options: list[dict[str, str]] = []
    for row in result.data or []:
        period = str(row.get("pay_period") or "").strip()
        if not period or period in seen:
            continue
        seen.add(period)
        options.append({"value": period, "label": period})
    return options


def _tech_mobile(run: dict | None) -> dict[str, Any]:
    if not run:
        return {"has_data": False, "pay_period": "", "grand_total": 0.0, "grand_hours": 0.0, "teams": []}
    snap = run.get("snapshot") or {}
    export = snap.get("export") or {}
    teams_out: list[dict[str, Any]] = []

    export_teams = export.get("teams") if isinstance(export, dict) else None
    if export_teams:
        for team in export_teams:
            rows = []
            for tech in team.get("technicians") or []:
                rows.append(
                    {
                        "name": str(tech.get("name") or "—"),
                        "hours": float(tech.get("hours") or 0),
                        "total_pay": float(tech.get("total_pay") or tech.get("combined_pay") or 0),
                    }
                )
            teams_out.append(
                {
                    "name": str(team.get("name") or "Team"),
                    "team_total": float(team.get("team_total") or 0),
                    "team_hours": float(team.get("team_hours") or 0),
                    "rows": rows,
                }
            )
    elif isinstance(snap.get("teams"), dict):
        for team_name, techs in snap["teams"].items():
            rows = []
            team_hours = 0.0
            team_total = 0.0
            for tech in techs or []:
                hours = float(tech.get("hours") or 0)
                dollars = float(tech.get("dollars") or 0)
                spiff = float(tech.get("spiff") or 0)
                train_pay = float(tech.get("train", 0) or tech.get("training_hours", 0) or 0)
                rate = float(tech.get("rate") or 0)
                est_total = dollars + spiff + (train_pay * rate if train_pay and rate else 0)
                team_hours += hours
                team_total += est_total
                rows.append({"name": str(tech.get("name") or "—"), "hours": hours, "total_pay": est_total})
            teams_out.append(
                {
                    "name": str(team_name or "Team"),
                    "team_total": team_total,
                    "team_hours": team_hours,
                    "rows": rows,
                }
            )

    totals = snap.get("totals") or {}
    export_totals = export if isinstance(export, dict) else {}
    return {
        "has_data": bool(teams_out),
        "pay_period": str(run.get("pay_period") or snap.get("pay_period") or export_totals.get("pay_period") or ""),
        "status": str(run.get("status") or ""),
        "grand_total": float(run.get("grand_total") or totals.get("grand_total") or export_totals.get("grand_total") or 0),
        "grand_hours": float(run.get("grand_hours") or totals.get("grand_hours") or export_totals.get("grand_hours") or 0),
        "teams": teams_out,
    }


def _advisor_mobile(run: dict | None) -> dict[str, Any]:
    if not run:
        return {"has_data": False, "pay_period": "", "grand_total": 0.0, "rows": []}
    snap = run.get("snapshot") or {}
    export = snap.get("export") or {}
    source = export.get("advisors") if isinstance(export, dict) and export.get("advisors") else snap.get("advisors")
    rows = []
    for adv in source or []:
        rows.append(
            {
                "name": str(adv.get("name") or "—"),
                "plan": str(adv.get("plan") or adv.get("plan_type") or "—"),
                "hours_sold": float(adv.get("hours_sold") or 0),
                "total_pay": float(adv.get("total_pay") or 0),
            }
        )
    totals = snap.get("totals") or {}
    return {
        "has_data": bool(rows),
        "pay_period": str(run.get("pay_period") or snap.get("pay_period") or export.get("pay_period") or ""),
        "status": str(run.get("status") or ""),
        "grand_total": float(run.get("grand_total") or totals.get("grand_total") or export.get("grand_total") or 0),
        "rows": rows,
    }


def _receptionist_mobile(run: dict | None) -> dict[str, Any]:
    if not run:
        return {"has_data": False, "pay_period": "", "grand_total": 0.0, "rows": []}
    snap = run.get("snapshot") or {}
    export = snap.get("export") or {}
    source = (
        export.get("employees")
        if isinstance(export, dict) and export.get("employees")
        else snap.get("employees")
    )
    rows = []
    for emp in source or []:
        rows.append(
            {
                "name": str(emp.get("name") or "—"),
                "type_label": str(emp.get("type_label") or emp.get("employee_type") or "—"),
                "appointments_set": int(emp.get("appointments_set") or 0),
                "total_pay": float(emp.get("total_pay") or 0),
            }
        )
    totals = snap.get("totals") or {}
    return {
        "has_data": bool(rows),
        "pay_period": str(run.get("pay_period") or snap.get("pay_period") or export.get("pay_period") or ""),
        "status": str(run.get("status") or ""),
        "grand_total": float(run.get("grand_total") or totals.get("grand_total") or export.get("grand_total") or 0),
        "rows": rows,
    }


def build_payroll_mobile_snapshot(*, pay_period: str | None = None) -> dict[str, Any]:
    client = get_fixed_ops_client()
    if client is None:
        return {
            "pay_period": pay_period or "",
            "available_periods": [],
            "technicians": _tech_mobile(None),
            "advisors": _advisor_mobile(None),
            "receptionists": _receptionist_mobile(None),
            "error": (
                "Fixed Ops Hub Supabase not configured. "
                "Set FIXED_OPS_SUPABASE_URL and FIXED_OPS_SUPABASE_KEY on the API."
            ),
        }

    period = str(pay_period or "").strip() or None
    errors: list[str] = []

    try:
        tech_run = _latest_run(client, "tech_payroll_runs", period)
    except Exception as exc:
        tech_run = None
        errors.append(f"technicians: {exc}")
    try:
        advisor_run = _latest_run(client, "advisor_payroll_runs", period)
    except Exception as exc:
        advisor_run = None
        errors.append(f"advisors: {exc}")
    try:
        receptionist_run = _latest_run(client, "receptionist_payroll_runs", period)
    except Exception as exc:
        receptionist_run = None
        errors.append(f"receptionists: {exc}")

    tech = _tech_mobile(tech_run)
    advisors = _advisor_mobile(advisor_run)
    receptionists = _receptionist_mobile(receptionist_run)

    active_period = (
        period
        or tech.get("pay_period")
        or advisors.get("pay_period")
        or receptionists.get("pay_period")
        or ""
    )

    periods = _period_options(client, "tech_payroll_runs")
    if not periods:
        periods = _period_options(client, "advisor_payroll_runs")
    if not periods:
        periods = _period_options(client, "receptionist_payroll_runs")

    has_any = tech.get("has_data") or advisors.get("has_data") or receptionists.get("has_data")
    err = "; ".join(errors)
    if not has_any and not err:
        err = "No payroll runs saved in Fixed Ops Hub yet."

    return {
        "pay_period": active_period,
        "available_periods": periods,
        "technicians": tech,
        "advisors": advisors,
        "receptionists": receptionists,
        "error": err,
    }
