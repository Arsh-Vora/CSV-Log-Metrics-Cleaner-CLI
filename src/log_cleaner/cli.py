from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from log_cleaner.exceptions import LogCleanerError, OutputWriteError, SchemaValidationError, StrictPolicyError
from log_cleaner.models import CleanerConfig, NanPolicy, SchemaSpec
from log_cleaner.readers import LogFormat, ReaderError, read_records
from log_cleaner.reporters import (
    write_cleaned_csv,
    write_cleaned_jsonl,
    write_quarantine_jsonl,
    write_summary_json,
    write_summary_markdown,
)
from log_cleaner.cleaner import LogCleaner


def _parse_csv_tuple(raw: str | None) -> tuple[str, ...]:
    if not raw:
        return ()
    return tuple(item.strip() for item in raw.split(",") if item.strip())


def _parse_bounds(raw_items: list[str] | None) -> dict[str, tuple[float | None, float | None]]:
    bounds: dict[str, tuple[float | None, float | None]] = {}
    if not raw_items:
        return bounds

    for item in raw_items:
        # Format: col:min:max (either min or max may be empty, e.g. loss:0: or acc:0:1)
        parts = item.split(":")
        if len(parts) != 3:
            raise argparse.ArgumentTypeError(
                f"Invalid bound '{item}'. Expected format 'column:min:max' (e.g. 'loss:0:' or 'acc:0:1')."
            )
        col, low_raw, high_raw = (p.strip() for p in parts)
        if not col:
            raise argparse.ArgumentTypeError(f"Invalid bound '{item}': missing column name.")
        low = float(low_raw) if low_raw != "" else None
        high = float(high_raw) if high_raw != "" else None
        bounds[col] = (low, high)
    return bounds


def _load_schema_file(schema_path: Path, cli_schema: SchemaSpec) -> SchemaSpec:
    try:
        payload: dict[str, Any] = json.loads(schema_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ReaderError(f"Failed to load schema file {schema_path}: {exc}") from exc

    raw_bounds = payload.get("range_bounds", {})
    bounds: dict[str, tuple[float | None, float | None]] = dict(cli_schema.range_bounds)
    for col, pair in raw_bounds.items():
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            raise ReaderError(f"Invalid range_bounds entry for '{col}' in {schema_path}")
        bounds[col] = (
            float(pair[0]) if pair[0] is not None else None,
            float(pair[1]) if pair[1] is not None else None,
        )

    aliases = dict(payload.get("aliases", {}))
    aliases.update(cli_schema.aliases)

    return SchemaSpec(
        required_columns=tuple(payload.get("required_columns", cli_schema.required_columns)),
        numeric_columns=tuple(payload.get("numeric_columns", cli_schema.numeric_columns)),
        integer_columns=tuple(payload.get("integer_columns", cli_schema.integer_columns)),
        range_bounds=bounds,
        allow_extra_columns=bool(payload.get("allow_extra_columns", cli_schema.allow_extra_columns)),
        aliases=aliases,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="log-cleaner",
        description="Validate, clean, quarantine, and summarize CSV/JSONL training logs.",
    )
    parser.add_argument("input_path", type=Path, help="Path to input CSV or JSONL log file.")
    parser.add_argument(
        "-o",
        "--output-dir",
        type=Path,
        default=Path("cleaned_output"),
        help="Directory for cleaned records, quarantine log, and summaries.",
    )
    parser.add_argument(
        "--format",
        choices=[fmt.value for fmt in LogFormat],
        default=None,
        help="Explicit input format override (auto-detected by default).",
    )
    parser.add_argument(
        "--output-format",
        choices=["jsonl", "csv"],
        default="jsonl",
        help="Format for cleaned records output.",
    )
    parser.add_argument(
        "--nan-policy",
        choices=[policy.value for policy in NanPolicy],
        default=NanPolicy.FLAG.value,
        help="How to handle NaN/missing values: drop, flag, or strict.",
    )
    parser.add_argument("--schema-file", type=Path, default=None, help="Optional JSON schema definition.")
    parser.add_argument("--required", default="", help="Comma-separated required columns.")
    parser.add_argument("--numeric", default="", help="Comma-separated float metric columns.")
    parser.add_argument("--integers", default="", help="Comma-separated integer columns.")
    parser.add_argument(
        "--bound",
        action="append",
        default=None,
        help="Range bound 'col:min:max' (repeatable).",
    )
    parser.add_argument(
        "--disallow-extra-columns",
        action="store_true",
        help="Warn on columns not present in schema.",
    )
    parser.add_argument(
        "--deduplicate-by",
        default="",
        help="Comma-separated columns for deduplication.",
    )
    parser.add_argument("--strict", action="store_true", help="Abort with exit code 1 on errors/policy hits.")
    parser.add_argument("--dry-run", action="store_true", help="Validate and summarize without writing files.")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    schema = SchemaSpec(
        required_columns=_parse_csv_tuple(args.required),
        numeric_columns=_parse_csv_tuple(args.numeric),
        integer_columns=_parse_csv_tuple(args.integers),
        range_bounds=_parse_bounds(args.bound),
        allow_extra_columns=not args.disallow_extra_columns,
    )

    try:
        if args.schema_file is not None:
            schema = _load_schema_file(args.schema_file, schema)

        config = CleanerConfig(
            input_path=args.input_path,
            output_dir=args.output_dir,
            schema=schema,
            nan_policy=NanPolicy(args.nan_policy),
            strict=args.strict,
            dry_run=args.dry_run,
            deduplicate_by=_parse_csv_tuple(args.deduplicate_by),
        )

        explicit_fmt = LogFormat(args.format) if args.format else None
        raw_records = read_records(config.input_path, explicit_format=explicit_fmt, aliases=schema.aliases)

        cleaner = LogCleaner(config)
        records = list(cleaner.clean_stream(raw_records))
        summary = cleaner.summary

        if not config.dry_run:
            cleaned_name = "cleaned.csv" if args.output_format == "csv" else "cleaned.jsonl"
            cleaned_path = config.output_dir / cleaned_name
            if args.output_format == "csv":
                write_cleaned_csv(records, cleaned_path)
            else:
                write_cleaned_jsonl(records, cleaned_path)

            write_quarantine_jsonl(records, config.output_dir / "quarantine.jsonl")
            write_summary_json(summary, config.output_dir / "summary.json")
            write_summary_markdown(summary, config.output_dir / "summary.md")

        print(
            f"Done: read={summary.total_rows_read}, cleaned={summary.cleaned_rows_written}, "
            f"quarantined={summary.quarantined_rows_written}, flagged={summary.flagged_rows_count}"
        )
        return 0
    except ReaderError as exc:
        print(f"Input error: {exc}", file=sys.stderr)
        return 2
    except OutputWriteError as exc:
        print(f"Output error: {exc}", file=sys.stderr)
        return 2
    except (SchemaValidationError, StrictPolicyError) as exc:
        print(f"Validation/policy error: {exc}", file=sys.stderr)
        return 1
    except LogCleanerError as exc:
        print(f"Cleaner error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())