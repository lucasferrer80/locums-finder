from __future__ import annotations

import html
import json
import re
from pathlib import Path

from .database import connect


def _safe(value: object) -> str:
    text = " ".join(str(value).split())
    text = html.escape(text, quote=False)
    return re.sub(r"([\\`*_{}\[\]()#+!|])", r"\\\1", text)


def _list_text(raw: str | None) -> str:
    if not raw:
        return "unknown"
    value = json.loads(raw)
    if not value:
        return "none"
    return "; ".join(_safe(item) for item in value)


def _value(value: object) -> str:
    return "unknown" if value is None or value == "" else _safe(value)


def generate_report(database: str | Path, *, run_id: int | None = None) -> str:
    with connect(database, read_only=True) as connection:
        selected_run = run_id
        if selected_run is None:
            row = connection.execute("SELECT MAX(id) AS id FROM runs").fetchone()
            selected_run = row["id"] if row else None
        if selected_run is None:
            return "No new opportunities."
        rows = connection.execute(
            """
            SELECT p.*, ri.appearance_reason
            FROM run_items AS ri
            JOIN postings AS p ON p.id = ri.posting_id
            WHERE ri.run_id = ?
            ORDER BY p.ranking_score DESC, p.id
            """,
            (selected_run,),
        ).fetchall()

    if not rows:
        return "No new opportunities."

    lines = ["# Locums Finder Report", "", f"Run ID: {selected_run}", ""]
    for row in rows:
        assumptions = _list_text(row["model_assumptions_json"])
        missing = _list_text(row["missing_information_json"])
        modeled = (
            "unknown"
            if row["modeled_income"] is None
            else f"${row['modeled_income']:,.2f}"
        )
        lines.extend(
            [
                f"## {_safe(row['title'])}",
                f"- Why shown: {row['appearance_reason']}",
                f"- Source: {_safe(row['source'])} — {_value(row['source_url'])}",
                f"- Specialty: {_safe(row['specialty'])}",
                f"- Geography: {_value(row['city'])}, {_value(row['state'])}",
                f"- Dates: {_value(row['start_date'])} to {_value(row['end_date'])}",
                f"- Schedule: {_value(row['schedule'])}",
                f"- Coverage type: {_value(row['coverage_type'])}",
                f"- Quoted compensation: {_value(row['quoted_compensation'])}",
                f"- Modeled income: {modeled}",
                f"- Model assumptions: {assumptions}",
                f"- Ranking: {row['ranking_score']:g} — {_safe(row['ranking_explanation'])}",
            ]
        )
        if row["facility_name"]:
            lines.append(f"- Confirmed facility as stated: {_safe(row['facility_name'])}")
        else:
            lines.extend(
                [
                    f"- Facility inference ({_value(row['facility_confidence'])}/100): {_value(row['facility_inference'])}",
                    f"- Facility evidence: {_value(row['facility_evidence'])}",
                    f"- Facility alternatives: {_list_text(row['facility_alternatives_json'])}",
                ]
            )
        lines.extend(
            [
                f"- Official contact route: {_value(row['official_contact_route'])}",
                f"- Missing information: {missing}",
                "- Recommended next decision: Review missing facts before any approval-gated action.",
                "",
            ]
        )
    return "\n".join(lines).rstrip()
