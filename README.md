# CSV Log & Metrics Cleaner CLI (`log-cleaner`)

A modular, Python standard-library CLI tool for streaming, validating, cleaning, quarantining, and summarizing CSV and JSONL/NDJSON logs with line-accurate error reporting.

Built around generator-based streaming (`yield`) and guard-style validation rather than heavy DataFrame dependencies, keeping memory usage predictable and raw/malformed rows auditable.

## Highlights

- **Stdlib-first ingestion & contracts:** Uses `pathlib`, `csv`, `json`, `dataclasses`, `enum`, and `argparse` with zero runtime third-party dependencies.
- **Generator streaming:** Processes CSV and JSONL/NDJSON files line-by-line while tracking 1-based line numbers.
- **Header & key normalization:** Trims, lowercases, normalizes `-`/whitespace to `_`, applies alias maps, and preserves duplicate/extra columns without silent overwrites.
- **Defensive validation (`LogValidator`):** Enforces required columns on first valid record (`SchemaValidationError`), detects missing tokens, `NaN`, and `±inf`, coerces integers/floats, and checks inclusive min/max range bounds.
- **Configurable policies (`LogCleaner`):** Supports `nan_policy` (`flag`, `drop`, `strict`), `--strict` mode (`StrictPolicyError`), `--dry-run`, and optional deduplication keys.
- **Streaming metric summaries:** Computes running `count`, `nan_count`, `min`, `max`, `mean`, and `latest` values without buffering the entire dataset for aggregation.
- **Deterministic exit codes:** `0` on success, `1` on schema/policy violations, `2` on input/output errors.

## Project Structure

```text
CSV-Log-Metrics-Cleaner-CLI/
├── pyproject.toml
├── .gitignore
├── README.md
├── src/
│   └── log_cleaner/
│       ├── __init__.py
│       ├── readers.py       # Format detection, CSV/JSONL streaming readers, key normalization
│       ├── models.py        # Dataclasses, Enums, SchemaSpec, CleanerConfig, RunSummary
│       ├── exceptions.py    # LogCleanerError, SchemaValidationError, StrictPolicyError, OutputWriteError
│       ├── validator.py     # Schema guards, NaN/inf detection, type coercion, range checks
│       ├── cleaner.py       # Policy engine, deduplication, running MetricSummary stats
│       ├── reporters.py     # Cleaned JSONL/CSV, quarantine JSONL, JSON & Markdown summaries
│       └── cli.py           # argparse entrypoint and exit-code handling
└── tests/
    ├── conftest.py
    ├── test_readers.py
    ├── test_validator.py
    ├── test_cleaner.py
    └── test_cli.py