from __future__ import annotations

import csv
import json
from collections.abc import Iterable
from dataclasses import asdict
from pathlib import Path
from typing import Any

from log_cleaner.exceptions import OutputWriteError
from log_cleaner.models import CleanedRecord, RunSummary


def _serialize_issue(issue: Any) -> dict[str, Any]:
    return {
        "line_number": issue.line_number,
        "column": issue.column,
        "severity": issue.severity.value if hasattr(issue.severity, "value") else str(issue.severity),
        "code": issue.code,
        "message": issue.message,
        "raw_value": issue.raw_value,
    }


def write_cleaned_jsonl(records: Iterable[CleanedRecord], path: Path) -> int:
    count = 0
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8", newline="\n") as handle:
            for record in records:
                if record.quarantined:
                    continue
                payload = {
                    "_line_number": record.line_number,
                    "_flagged": record.flagged,
                    **record.data,
                }
                handle.write(json.dumps(payload, ensure_ascii=False, allow_nan=False) + "\n")
                count += 1
        return count
    except (OSError, TypeError, ValueError) as exc:
        raise OutputWriteError(f"Failed to write cleaned JSONL to {path}: {exc}") from exc


def write_cleaned_csv(records: Iterable[CleanedRecord], path: Path) -> int:
    rows: list[dict[str, Any]] = []
    fieldnames: list[str] = ["_line_number", "_flagged"]
    seen_fields = set(fieldnames)

    for record in records:
        if record.quarantined:
            continue
        row: dict[str, Any] = {
            "_line_number": record.line_number,
            "_flagged": record.flagged,
        }
        for key, value in record.data.items():
            if isinstance(value, (list, dict)):
                row[key] = json.dumps(value, ensure_ascii=False)
            else:
                row[key] = value
            if key not in seen_fields:
                seen_fields.add(key)
                fieldnames.append(key)
        rows.append(row)

    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)
        return len(rows)
    except (OSError, TypeError, ValueError) as exc:
        raise OutputWriteError(f"Failed to write cleaned CSV to {path}: {exc}") from exc


def write_quarantine_jsonl(records: Iterable[CleanedRecord], path: Path) -> int:
    count = 0
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8", newline="\n") as handle:
            for record in records:
                if not record.quarantined:
                    continue
                payload = {
                    "line_number": record.line_number,
                    "data": record.data,
                    "renamed_columns": record.renamed_columns,
                    "issues": [_serialize_issue(i) for i in record.issues],
                }
                handle.write(json.dumps(payload, ensure_ascii=False) + "\n")
                count += 1
        return count
    except (OSError, TypeError, ValueError) as exc:
        raise OutputWriteError(f"Failed to write quarantine log to {path}: {exc}") from exc


def write_summary_json(summary: RunSummary, path: Path) -> None:
    metrics_payload = {
        col: {
            "count": m.count,
            "nan_count": m.nan_count,
            "min": m.min_value,
            "max": m.max_value,
            "mean": m.mean_value,
            "latest": m.latest_value,
        }
        for col, m in sorted(summary.metric_summaries.items())
    }
    payload = {
        "total_rows_read": summary.total_rows_read,
        "malformed_rows_read": summary.malformed_rows_read,
        "cleaned_rows_written": summary.cleaned_rows_written,
        "quarantined_rows_written": summary.quarantined_rows_written,
        "flagged_rows_count": summary.flagged_rows_count,
        "duplicate_rows_skipped": summary.duplicate_rows_skipped,
        "dropped_nan_cells": summary.dropped_nan_cells,
        "flagged_nan_cells": summary.flagged_nan_cells,
        "renamed_columns": summary.renamed_columns,
        "metric_summaries": metrics_payload,
        "issues": [_serialize_issue(i) for i in summary.issues],
        "elapsed_seconds": round(summary.elapsed_seconds, 6),
    }
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    except OSError as exc:
        raise OutputWriteError(f"Failed to write JSON summary to {path}: {exc}") from exc


def write_summary_markdown(summary: RunSummary, path: Path) -> None:
    lines = [
        "# Log Cleaning Summary",
        "",
        "## Counts",
        f"- Total rows read: {summary.total_rows_read}",
        f"- Malformed rows read: {summary.malformed_rows_read}",
        f"- Cleaned rows written: {summary.cleaned_rows_written}",
        f"- Quarantined rows written: {summary.quarantined_rows_written}",
        f"- Flagged rows: {summary.flagged_rows_count}",
        f"- Duplicate rows skipped: {summary.duplicate_rows_skipped}",
        f"- Dropped NaN/missing cells: {summary.dropped_nan_cells}",
        f"- Flagged NaN/missing cells: {summary.flagged_nan_cells}",
        f"- Elapsed (s): {summary.elapsed_seconds:.4f}",
        "",
        "## Renamed Columns",
    ]
    if summary.renamed_columns:
        for src, dst in sorted(summary.renamed_columns.items()):
            lines.append(f"- `{src}` -> `{dst}`")
    else:
        lines.append("- None")

    lines.extend(["", "## Metrics"])
    if summary.metric_summaries:
        lines.append("| Column | Count | NaNs | Min | Max | Mean | Latest |")
        lines.append("| :--- | ---: | ---: | ---: | ---: | ---: | ---: |")
        for col, m in sorted(summary.metric_summaries.items()):
            mean_str = f"{m.mean_value:.6g}" if m.mean_value is not None else "n/a"
            min_str = f"{m.min_value:.6g}" if m.min_value is not None else "n/a"
            max_str = f"{m.max_value:.6g}" if m.max_value is not None else "n/a"
            latest_str = f"{m.latest_value:.6g}" if m.latest_value is not None else "n/a"
            lines.append(
                f"| `{col}` | {m.count} | {m.nan_count} | {min_str} | {max_str} | {mean_str} | {latest_str} |"
            )
    else:
        lines.append("- None")

    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    except OSError as exc:
        raise OutputWriteError(f"Failed to write Markdown summary to {path}: {exc}") from exc