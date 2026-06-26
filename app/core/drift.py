"""
Schema drift detection. The contract is a frozen snapshot of what a human
approved at review time — but the real database keeps changing underneath
it. This module re-introspects the live schema and diffs it against the
contract, so drift gets caught explicitly instead of causing silent wrong
answers (a column type change) or confusing rejections (a column rename).

Three drift cases:
  1. MISSING   - a contracted column no longer exists in the live schema
                 (renamed or dropped). Marked stale, excluded from queries.
  2. TYPE_CHANGED - a contracted column still exists but its data type
                 changed (e.g. NUMERIC -> TEXT). Marked stale, since the
                 approved unit/range assumptions may no longer hold.
  3. NEW       - a live column exists that the contract doesn't know about
                 yet. Surfaced as "pending annotation", not blocking
                 anything, but visible so it doesn't stay invisible forever.
"""

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone

from app.db.introspect import introspect_database


@dataclass
class DriftReport:
    missing_columns: list[str] = field(default_factory=list)
    type_changed_columns: list[dict] = field(default_factory=list)
    new_columns: list[str] = field(default_factory=list)
    checked_at: str = ""

    @property
    def has_drift(self) -> bool:
        return bool(self.missing_columns or self.type_changed_columns)

    def to_dict(self) -> dict:
        return {
            "checked_at": self.checked_at,
            "has_drift": self.has_drift,
            "missing_columns": self.missing_columns,
            "type_changed_columns": self.type_changed_columns,
            "new_columns": self.new_columns,
        }


def _live_schema_map(database_url: str) -> dict[str, str]:
    """Returns {table.column: data_type} for everything currently in the DB."""
    tables = introspect_database(database_url)
    live = {}
    for t in tables:
        for c in t.columns:
            live[f"{t.name}.{c.name}"] = c.data_type
    return live


def check_drift(contract: dict, database_url: str) -> DriftReport:
    live = _live_schema_map(database_url)
    contracted_columns = contract.get("columns", {})

    missing = []
    type_changed = []

    for col_key, meta in contracted_columns.items():
        if meta.get("status") == "stale":
            continue
        if col_key not in live:
            missing.append(col_key)
        else:
            contracted_type = meta.get("observed_type")
            live_type = live[col_key]
            if contracted_type and contracted_type != live_type:
                type_changed.append({
                    "column": col_key,
                    "contracted_type": contracted_type,
                    "live_type": live_type,
                })

    new_columns = [k for k in live if k not in contracted_columns]

    return DriftReport(
        missing_columns=missing,
        type_changed_columns=type_changed,
        new_columns=new_columns,
        checked_at=datetime.now(timezone.utc).isoformat(),
    )


def apply_drift_to_contract(contract: dict, report: DriftReport) -> dict:
    for col_key in report.missing_columns:
        contract["columns"][col_key]["status"] = "stale"
        contract["columns"][col_key]["stale_reason"] = "column missing from live schema"
        contract["columns"][col_key]["flagged_at"] = report.checked_at

    for change in report.type_changed_columns:
        col_key = change["column"]
        contract["columns"][col_key]["status"] = "stale"
        contract["columns"][col_key]["stale_reason"] = (
            f"type changed: {change['contracted_type']} -> {change['live_type']}"
        )
        contract["columns"][col_key]["flagged_at"] = report.checked_at

    contract["last_drift_check"] = report.checked_at
    contract["pending_new_columns"] = report.new_columns
    return contract


def run_drift_check(contract_path: str, database_url: str) -> DriftReport:
    with open(contract_path) as f:
        contract = json.load(f)

    report = check_drift(contract, database_url)

    if report.has_drift or report.new_columns:
        contract = apply_drift_to_contract(contract, report)
        with open(contract_path, "w") as f:
            json.dump(contract, f, indent=2)

    return report
