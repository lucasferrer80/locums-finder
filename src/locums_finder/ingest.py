from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .database import connect, initialize_database
from .ranking import load_profile, score_posting

MATERIAL_FIELDS = (
    "source_url",
    "title",
    "specialty",
    "facility_name",
    "city",
    "state",
    "region",
    "coverage_type",
    "start_date",
    "end_date",
    "schedule",
    "shift_details",
    "call_details",
    "callback_details",
    "weekend_details",
    "quoted_compensation",
    "normalized_rate",
    "modeled_income",
    "model_assumptions",
    "official_contact_route",
    "evidence_excerpt",
    "facility_inference",
    "facility_confidence",
    "facility_evidence",
    "facility_alternatives",
    "facility_missing_information",
    "missing_information",
    "status",
)


@dataclass(frozen=True)
class IngestResult:
    run_id: int
    inserted: int
    changed: int
    duplicates: int
    blocked: int
    rejected: int


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _digest(value: Any) -> str:
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def _identity_key(posting: dict[str, Any]) -> str:
    source_id = posting.get("source_posting_id")
    if source_id:
        stable = [posting["source"], str(source_id)]
    else:
        stable = [
            posting["source"],
            posting["title"],
            posting.get("specialty"),
            posting.get("city"),
            posting.get("state"),
        ]
    return _digest(stable)


def _fingerprint(posting: dict[str, Any]) -> str:
    return _digest({field: posting.get(field) for field in MATERIAL_FIELDS})


def _load_records(path: Path) -> list[dict[str, Any]]:
    if path.stat().st_size > 10 * 1024 * 1024:
        raise ValueError("Input exceeds the 10 MiB safety limit")
    if path.suffix.lower() == ".jsonl":
        values = [
            json.loads(line)
            for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
    elif path.suffix.lower() == ".json":
        value = json.loads(path.read_text(encoding="utf-8"))
        values = value if isinstance(value, list) else [value]
    else:
        raise ValueError("Input must use .json or .jsonl")
    if not all(isinstance(item, dict) for item in values):
        raise ValueError("Every input record must be a JSON object")
    return values


def _validate_posting(posting: dict[str, Any]) -> None:
    for field in ("source", "title", "specialty"):
        if not isinstance(posting.get(field), str) or not posting[field].strip():
            raise ValueError(f"Posting requires a non-empty {field}")
    confidence = posting.get("facility_confidence")
    if confidence is not None and (not isinstance(confidence, int) or not 0 <= confidence <= 100):
        raise ValueError("facility_confidence must be an integer from 0 to 100")
    if posting.get("facility_inference") and confidence is None:
        raise ValueError("facility_inference requires facility_confidence")
    if posting.get("facility_inference") and not posting.get("facility_evidence"):
        raise ValueError("facility_inference requires facility_evidence")


def _json_or_none(value: Any) -> str | None:
    return None if value is None else _canonical(value)


def _storage_values(posting: dict[str, Any]) -> dict[str, Any]:
    direct = (
        "source",
        "source_url",
        "source_posting_id",
        "title",
        "specialty",
        "facility_name",
        "city",
        "state",
        "region",
        "coverage_type",
        "start_date",
        "end_date",
        "schedule",
        "shift_details",
        "call_details",
        "callback_details",
        "weekend_details",
        "quoted_compensation",
        "modeled_income",
        "official_contact_route",
        "evidence_excerpt",
        "facility_inference",
        "facility_confidence",
        "facility_evidence",
        "status",
    )
    values = {field: posting.get(field) for field in direct}
    values["status"] = posting.get("status", "open")
    for column, field in (
        ("normalized_rate_json", "normalized_rate"),
        ("model_assumptions_json", "model_assumptions"),
        ("facility_alternatives_json", "facility_alternatives"),
        ("facility_missing_information_json", "facility_missing_information"),
        ("missing_information_json", "missing_information"),
    ):
        values[column] = _json_or_none(posting.get(field))
    return values


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def ingest_file(
    database: str | Path,
    input_path: str | Path,
    *,
    profile_path: str | Path | None = None,
    observed_at: str | None = None,
) -> IngestResult:
    database_path = Path(database)
    source_path = Path(input_path).expanduser().resolve()
    timestamp = observed_at or _now()
    records = _load_records(source_path)
    profile = load_profile(profile_path)
    initialize_database(database_path)

    inserted = changed = duplicates = blocked = rejected = 0
    with connect(database_path) as connection:
        cursor = connection.execute(
            "INSERT INTO runs(started_at, input_name) VALUES (?, ?)",
            (timestamp, source_path.name),
        )
        run_id = int(cursor.lastrowid)
        for posting in records:
            if posting.get("record_type") == "blocked_source":
                source = posting.get("source")
                reason = posting.get("reason")
                if not isinstance(source, str) or not source.strip():
                    connection.execute(
                        "INSERT INTO rejected_records(run_id, reason, payload_json, rejected_at) "
                        "VALUES (?, ?, ?, ?)",
                        (run_id, "Blocked-source record requires source", _canonical(posting), timestamp),
                    )
                    rejected += 1
                    continue
                if not isinstance(reason, str) or not reason.strip():
                    connection.execute(
                        "INSERT INTO rejected_records(run_id, reason, payload_json, rejected_at) "
                        "VALUES (?, ?, ?, ?)",
                        (run_id, "Blocked-source record requires reason", _canonical(posting), timestamp),
                    )
                    rejected += 1
                    continue
                connection.execute(
                    "INSERT INTO source_events(run_id, source, source_url, status, reason, recorded_at) "
                    "VALUES (?, ?, ?, 'blocked', ?, ?)",
                    (run_id, source, posting.get("source_url"), reason, timestamp),
                )
                blocked += 1
                continue
            try:
                _validate_posting(posting)
            except ValueError as exc:
                connection.execute(
                    "INSERT INTO rejected_records(run_id, reason, payload_json, rejected_at) "
                    "VALUES (?, ?, ?, ?)",
                    (run_id, str(exc), _canonical(posting), timestamp),
                )
                rejected += 1
                continue
            ranking_score, ranking_explanation = score_posting(posting, profile)
            identity_key = _identity_key(posting)
            fingerprint = _fingerprint(posting)
            payload_json = _canonical(posting)
            existing = connection.execute(
                "SELECT id, fingerprint, payload_json FROM postings WHERE identity_key = ?",
                (identity_key,),
            ).fetchone()
            if existing is not None and existing["fingerprint"] == fingerprint:
                connection.execute(
                    "UPDATE postings SET last_seen = ?, ranking_score = ?, ranking_explanation = ? WHERE id = ?",
                    (timestamp, ranking_score, ranking_explanation, existing["id"]),
                )
                duplicates += 1
                continue
            if existing is not None:
                previous_payload = json.loads(existing["payload_json"])
                changed_fields = sorted(
                    field
                    for field in MATERIAL_FIELDS
                    if previous_payload.get(field) != posting.get(field)
                )
                connection.execute(
                    """
                    INSERT INTO posting_history(
                        posting_id, run_id, changed_at, changed_fields_json,
                        previous_fingerprint, new_fingerprint,
                        previous_payload_json, new_payload_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        existing["id"], run_id, timestamp, _canonical(changed_fields),
                        existing["fingerprint"], fingerprint,
                        existing["payload_json"], payload_json,
                    ),
                )
                values = _storage_values(posting)
                assignments = ", ".join(f"{column} = ?" for column in values)
                connection.execute(
                    f"UPDATE postings SET fingerprint = ?, {assignments}, last_seen = ?, payload_json = ?, ranking_score = ?, ranking_explanation = ? WHERE id = ?",
                    (
                        fingerprint, *values.values(), timestamp, payload_json,
                        ranking_score, ranking_explanation, existing["id"],
                    ),
                )
                connection.execute(
                    "INSERT INTO run_items(run_id, posting_id, appearance_reason) "
                    "VALUES (?, ?, 'material_change')",
                    (run_id, existing["id"]),
                )
                changed += 1
                continue
            cursor = connection.execute(
                """
                INSERT INTO postings(
                    identity_key, fingerprint, source, source_url, source_posting_id,
                    title, specialty, facility_name, city, state, region, coverage_type,
                    start_date, end_date, schedule, shift_details, call_details,
                    callback_details, weekend_details, quoted_compensation,
                    normalized_rate_json, modeled_income, model_assumptions_json,
                    official_contact_route, evidence_excerpt, facility_inference,
                    facility_confidence, facility_evidence, facility_alternatives_json,
                    facility_missing_information_json, missing_information_json,
                    first_seen, last_seen, status, payload_json, ranking_score,
                    ranking_explanation
                ) VALUES (
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
                )
                """,
                (
                    identity_key, fingerprint, posting["source"], posting.get("source_url"),
                    posting.get("source_posting_id"), posting["title"], posting["specialty"],
                    posting.get("facility_name"), posting.get("city"), posting.get("state"),
                    posting.get("region"), posting.get("coverage_type"), posting.get("start_date"),
                    posting.get("end_date"), posting.get("schedule"), posting.get("shift_details"),
                    posting.get("call_details"), posting.get("callback_details"),
                    posting.get("weekend_details"), posting.get("quoted_compensation"),
                    _json_or_none(posting.get("normalized_rate")), posting.get("modeled_income"),
                    _json_or_none(posting.get("model_assumptions")), posting.get("official_contact_route"),
                    posting.get("evidence_excerpt"), posting.get("facility_inference"),
                    posting.get("facility_confidence"), posting.get("facility_evidence"),
                    _json_or_none(posting.get("facility_alternatives")),
                    _json_or_none(posting.get("facility_missing_information")),
                    _json_or_none(posting.get("missing_information")), timestamp, timestamp,
                    posting.get("status", "open"), payload_json, ranking_score,
                    ranking_explanation,
                ),
            )
            posting_id = int(cursor.lastrowid)
            connection.execute(
                "INSERT INTO run_items(run_id, posting_id, appearance_reason) VALUES (?, ?, 'new')",
                (run_id, posting_id),
            )
            inserted += 1
        connection.execute(
            "UPDATE runs SET completed_at = ?, inserted_count = ?, changed_count = ?, "
            "duplicate_count = ?, blocked_count = ?, rejected_count = ? WHERE id = ?",
            (timestamp, inserted, changed, duplicates, blocked, rejected, run_id),
        )
    return IngestResult(run_id, inserted, changed, duplicates, blocked, rejected)
