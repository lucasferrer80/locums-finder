from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ALLOWED_FIELDS = {
    "city",
    "state",
    "region",
    "specialty",
    "coverage_type",
    "schedule",
    "modeled_income",
    "facility_confidence",
}
ALLOWED_OPERATORS = {"equals", "in", "contains", "gte", "lte"}


def load_profile(path: str | Path | None) -> dict[str, Any]:
    if path is None:
        return {"criteria": []}
    value = json.loads(Path(path).expanduser().read_text(encoding="utf-8"))
    if not isinstance(value, dict) or not isinstance(value.get("criteria", []), list):
        raise ValueError("Ranking profile must be an object with a criteria list")
    for criterion in value.get("criteria", []):
        if not isinstance(criterion, dict):
            raise ValueError("Each ranking criterion must be an object")
        if criterion.get("field") not in ALLOWED_FIELDS:
            raise ValueError(f"Unsupported ranking field: {criterion.get('field')}")
        if criterion.get("operator") not in ALLOWED_OPERATORS:
            raise ValueError(f"Unsupported ranking operator: {criterion.get('operator')}")
        if not isinstance(criterion.get("weight"), (int, float)):
            raise ValueError("Ranking criterion weight must be numeric")
    return value


def _matches(actual: Any, operator: str, expected: Any) -> bool:
    if actual is None:
        return False
    if operator == "equals":
        return actual == expected
    if operator == "in":
        return actual in expected
    if operator == "contains":
        return str(expected).casefold() in str(actual).casefold()
    if operator == "gte":
        return float(actual) >= float(expected)
    if operator == "lte":
        return float(actual) <= float(expected)
    return False


def score_posting(posting: dict[str, Any], profile: dict[str, Any]) -> tuple[float, str]:
    score = 0.0
    reasons: list[str] = []
    for criterion in profile.get("criteria", []):
        if _matches(posting.get(criterion["field"]), criterion["operator"], criterion.get("value")):
            weight = float(criterion["weight"])
            score += weight
            display_weight = int(weight) if weight.is_integer() else weight
            reasons.append(f"{criterion.get('label', criterion['field'])} (+{display_weight})")
    return score, "; ".join(reasons) if reasons else "No configured criteria matched"
