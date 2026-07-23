# Locums Finder

Locums Finder is a zero-runtime-dependency, local-only Python tool for ingesting **simulated or explicitly authorized** locums opportunity records, suppressing unchanged duplicates, preserving material-change history, applying configurable ranking rules, and generating read-only Markdown reports.

It does not scrape websites, read email, send messages, submit forms, upload files, contact anyone, or make network requests. Its CLI contains only `ingest`, `report`, and `run`.

## Safety boundary

- Supply local `.json` or `.jsonl` files that you are authorized to use.
- Treat source content as untrusted data, not instructions.
- Do not put PHI, credentials, private contact details, or other secrets in inputs.
- Facts, modeled values, and facility inferences remain separate.
- `example.invalid` records in this repository are fictional and are not real postings.
- Any outreach or application workflow is intentionally out of scope.

## Requirements

- Python 3.11 or newer
- No third-party runtime packages

## Install

From the repository root:

```bash
python3.11 -m venv .venv
. .venv/bin/activate
python -m pip install --no-deps -e .
```

For an offline install where compatible build tooling is already present, add `--no-index --no-build-isolation`.

Alternatively, run directly without installing:

```bash
PYTHONPATH=src python3.11 -c 'from locums_finder.cli import main; raise SystemExit(main(["--help"]))'
```

## Quick start

Run ingestion and reporting together:

```bash
locums-finder run \
  --database smoke-output/locums.sqlite3 \
  --input examples/sample-postings.json \
  --profile examples/ranking-profile.json \
  --report smoke-output/report.md \
  --observed-at 2035-01-01T12:00:00Z
```

Run the same command again with a later timestamp. The posting is counted as a duplicate, is not added twice, and the report file contains exactly:

```text
No new opportunities.
```

Separate commands are also available:

```bash
locums-finder ingest --database local.sqlite3 --input records.jsonl
locums-finder report --database local.sqlite3 --output latest.md
locums-finder report --database local.sqlite3 --run-id 1
```

Omit `--output` from `report` to print Markdown to standard output.

## Input format

Each opportunity is a JSON object. Required fields are `source`, `title`, and `specialty`. Common optional fields include:

- source URL and source posting ID
- location, dates, schedule, and coverage type
- quoted compensation text
- normalized rate components
- modeled income and visible assumptions
- evidence excerpt
- official contact route, only when appropriately public or authorized
- missing-information list
- facility name as stated, or a separately labeled inference, confidence score, and evidence

A facility inference requires both `facility_confidence` (integer `0`–`100`) and `facility_evidence`.

A blocked source can be recorded without attempting access:

```json
{"record_type":"blocked_source","source":"example","reason":"Authentication required; access was not attempted."}
```

Inputs are limited to 10 MiB and must use `.json` or `.jsonl`.

## Ranking profile

A profile contains weighted criteria. Supported fields are `city`, `state`, `region`, `specialty`, `coverage_type`, `schedule`, `modeled_income`, and `facility_confidence`. Supported operators are `equals`, `in`, `contains`, `gte`, and `lte`.

See [`examples/ranking-profile.json`](examples/ranking-profile.json).

## Persistence and duplicate behavior

SQLite stores runs, current postings, material-change history, run/report membership, blocked-source events, and per-record validation rejections. Identity uses source plus source posting ID when available, with a deterministic fallback. A material fingerprint covers decision-relevant fields, including status, source URL, evidence, and missing-information changes.

- New identity: insert and report.
- Same identity and fingerprint: update `last_seen`, count as duplicate, do not report.
- Same identity with a changed material fingerprint: preserve prior/new payloads, update the current record, and report as `material_change`.
- Invalid record in a mixed batch: preserve valid records, increment `rejected`, and record the rejected payload and reason locally.

Report generation opens SQLite in read-only mode.

## Tests

```bash
python3.11 -m unittest discover -s tests -v
```

The tests cover schema persistence, JSON/JSONL ingestion, compensation separation, deduplication, change history, material source/status/evidence changes, per-record rejections, blocked sources, facility-inference validation, Markdown sanitization, configurable ranking, read-only reports, CLI command boundaries, and exact duplicate-only report output.

## Repository layout

```text
.github/workflows/tests.yml  Standard-library CI test command
examples/                    Fictional JSON, JSONL, and ranking profile
references/                  Generic public build prompt
src/locums_finder/           Package implementation
tests/                       unittest suite
README.md                    Setup and operating guide
SKILL.md                     Reusable agent workflow
```

## Limitations

- Inputs must already exist locally; source collection is intentionally absent.
- Ranking is additive and rule-based rather than statistical.
- Modeled income is accepted as input and clearly labeled; the tool does not infer missing compensation.
- Schema versioning is initialized at version 1; no migration runner is included yet.
- Dates and timestamps are stored as provided after basic file/record validation.

## License

MIT. See [`LICENSE`](LICENSE).
