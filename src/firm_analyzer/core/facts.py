"""Checked figures about a firm: headcount, yearly revenue and court or exchange events.

`facts.json` sits next to summary.md, is optional, and holds only what the profile's
sources state::

    {
      "employees": {"count": 162, "as_of": "2026-09"},
      "revenue": {"eok": 131.0, "year": 2025},
      "alerts": [{"kind": "trading_halt", "date": "2025-08",
                  "text": "코스닥 거래정지(2026-08-28 보도 기준)", "url": "https://…"}]
    }

`eok` is 억원 (100 million won). A figure nobody publishes is left out or null, never
guessed. An alert is a dated event with a source, not a judgement: see ALERT_KINDS.
"""

import re
from typing import Any, Optional

FACTS_FILE = "facts.json"
#: The events a reader should know before applying, with the site's label for each.
ALERT_KINDS = {
    "bankruptcy": "파산 선고",
    "rehabilitation": "회생절차",
    "trading_halt": "주식 거래정지",
}
KEYS = {
    "employees": {"count", "as_of"},
    "revenue": {"eok", "year"},
}
ALERT_KEYS = {"kind", "date", "text", "url"}
DAY_OR_MONTH = re.compile(r"^20\d\d-(?:0[1-9]|1[0-2])(?:-(?:0[1-9]|[12]\d|3[01]))?$")


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def facts_problems(facts: Any) -> list[str]:
    """What is wrong with a facts.json record; empty when it can be used."""
    if not isinstance(facts, dict):
        return ["facts.json must hold an object"]
    problems = [f"unknown key: {key}" for key in facts if key not in (*KEYS, "alerts")]
    for name, keys in KEYS.items():
        value = facts.get(name)
        if value is not None and (not isinstance(value, dict) or set(value) != keys):
            problems.append(f"{name} must be null or have exactly: {', '.join(sorted(keys))}")
    if problems:
        return problems

    employees, revenue = facts.get("employees"), facts.get("revenue")
    if employees:
        if not isinstance(employees["count"], int) or isinstance(employees["count"], bool) or employees["count"] < 1:
            problems.append("employees.count must be a whole number above 0")
        if not DAY_OR_MONTH.match(str(employees["as_of"])):
            problems.append("employees.as_of must be YYYY-MM or YYYY-MM-DD")
    if revenue:
        if not _is_number(revenue["eok"]) or revenue["eok"] < 0:
            problems.append("revenue.eok must be a number in 억원, 0 or more")
        if not isinstance(revenue["year"], int) or not 2000 <= revenue["year"] <= 2100:
            problems.append("revenue.year must be the year the revenue is for")

    alerts = facts.get("alerts") or []
    if not isinstance(alerts, list):
        return [*problems, "alerts must be a list"]
    for alert in alerts:
        if not isinstance(alert, dict) or set(alert) != ALERT_KEYS:
            problems.append(f"an alert must have exactly: {', '.join(sorted(ALERT_KEYS))}")
        elif alert["kind"] not in ALERT_KINDS:
            problems.append(f"alert kind must be one of {', '.join(ALERT_KINDS)}, not {alert['kind']}")
        elif not DAY_OR_MONTH.match(str(alert["date"])) or not str(alert["text"]).strip():
            problems.append("an alert needs a date (YYYY-MM or YYYY-MM-DD) and a text")
        elif not str(alert["url"]).startswith(("http://", "https://")):
            problems.append("an alert needs the address of its source")
    return problems


def usable_facts(facts: Any) -> Optional[dict]:
    """A loaded facts.json with every key present, or None when it can't be used."""
    if facts_problems(facts):
        return None
    return {"employees": facts.get("employees"), "revenue": facts.get("revenue"),
            "alerts": facts.get("alerts") or []}


def facts_row(facts: Optional[dict]) -> dict:
    """The facts a firm list filters by, flat."""
    employees = (facts or {}).get("employees") or {}
    revenue = (facts or {}).get("revenue") or {}
    return {
        "employees": employees.get("count"),
        "revenue_eok": revenue.get("eok"),
        "revenue_year": revenue.get("year"),
        "alerts": [alert["kind"] for alert in (facts or {}).get("alerts") or []],
    }


def facts_columns(facts: Optional[dict]) -> dict:
    """The same, as CSV columns."""
    row = facts_row(facts)
    employees = (facts or {}).get("employees") or {}
    return {
        "employees": "" if row["employees"] is None else row["employees"],
        "employees_as_of": employees.get("as_of", ""),
        "revenue_eok": "" if row["revenue_eok"] is None else row["revenue_eok"],
        "revenue_year": row["revenue_year"] or "",
        "alerts": "|".join(row["alerts"]),
    }
