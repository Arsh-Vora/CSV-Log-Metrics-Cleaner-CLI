from __future__ import annotations

import csv
import json
from collections.abc import Iterator
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any


class LogFormat(str, Enum):
    CSV = "csv"
    JSONL = "jsonl"


class ReaderError(Exception):
    """Raised when a log file cannot be read or its format cannot be determined."""


@dataclass(slots=True)
class RawRecord:
    line_number: int
    data: dict[str, Any]
    malformed: bool = False
    raw_line: str | None = None
    error: str | None = None
    renamed_columns: dict[str, str] = field(default_factory=dict)


def normalize_key(key: str, aliases: dict[str, str] | None = None) -> str:
    cleaned = "_".join(key.strip().lower().replace("-", "_").split())
    if aliases and cleaned in aliases:
        return aliases[cleaned]
    return cleaned


def normalize_record_keys(
    row: dict[str, Any], aliases: dict[str, str] | None = None
) -> tuple[dict[str, Any], dict[str, str]]:
    normalized: dict[str, Any] = {}
    renamed: dict[str, str] = {}

    for raw_key, value in row.items():
        if raw_key is None:
            key = "_extra"
            target = key
        else:
            key = raw_key.strip()
            target = normalize_key(key, aliases=aliases)

        if target != key:
            renamed[key] = target

        if target in normalized:
            suffix = 2
            candidate = f"{target}_{suffix}"
            while candidate in normalized:
                suffix += 1
                candidate = f"{target}_{suffix}"
            normalized[candidate] = value
        else:
            normalized[target] = value

    return normalized, renamed


def detect_format(path: Path, explicit_format: LogFormat | None = None) -> LogFormat:
    if explicit_format is not None:
        return explicit_format

    if not path.exists():
        raise ReaderError(f"File does not exist: {path}")
    if not path.is_file():
        raise ReaderError(f"Expected a file, got directory: {path}")

    suffix = path.suffix.lower()
    if suffix == ".csv":
        return LogFormat.CSV
    if suffix in {".jsonl", ".ndjson"}:
        return LogFormat.JSONL

    try:
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            for line in handle:
                stripped = line.strip()
                if not stripped:
                    continue
                if stripped.startswith("{"):
                    return LogFormat.JSONL
                return LogFormat.CSV
    except OSError as exc:
        raise ReaderError(f"Failed to inspect file {path}: {exc}") from exc

    raise ReaderError(f"Cannot determine log format for empty file: {path}")


def read_csv_records(
    path: Path,
    aliases: dict[str, str] | None = None,
    encoding: str = "utf-8-sig",
) -> Iterator[RawRecord]:
    try:
        with path.open("r", encoding=encoding, newline="") as handle:
            reader = csv.DictReader(handle)
            if reader.fieldnames is None:
                raise ReaderError(f"CSV file has no header row: {path}")

            for line_number, row in enumerate(reader, start=2):
                if all(v is None or str(v).strip() == "" for v in row.values()):
                    continue

                extra_values = row.pop(None, None)
                normalized, renamed = normalize_record_keys(row, aliases=aliases)

                if extra_values:
                    normalized["_extra_columns"] = extra_values
                    yield RawRecord(
                        line_number=line_number,
                        data=normalized,
                        malformed=True,
                        error="Jagged CSV row: extra columns beyond header",
                        renamed_columns=renamed,
                    )
                    continue

                yield RawRecord(
                    line_number=line_number,
                    data=normalized,
                    renamed_columns=renamed,
                )
    except ReaderError:
        raise
    except (OSError, UnicodeDecodeError, csv.Error) as exc:
        raise ReaderError(f"Failed to read CSV {path}: {exc}") from exc


def read_jsonl_records(
    path: Path,
    aliases: dict[str, str] | None = None,
    encoding: str = "utf-8-sig",
) -> Iterator[RawRecord]:
    try:
        with path.open("r", encoding=encoding) as handle:
            for line_number, raw_line in enumerate(handle, start=1):
                stripped = raw_line.strip()
                if not stripped:
                    continue

                try:
                    parsed = json.loads(stripped)
                except json.JSONDecodeError as exc:
                    yield RawRecord(
                        line_number=line_number,
                        data={},
                        malformed=True,
                        raw_line=stripped,
                        error=f"Invalid JSON: {exc.msg}",
                    )
                    continue

                if not isinstance(parsed, dict):
                    yield RawRecord(
                        line_number=line_number,
                        data={"_value": parsed},
                        malformed=True,
                        raw_line=stripped,
                        error=f"Expected JSON object, got {type(parsed).__name__}",
                    )
                    continue

                normalized, renamed = normalize_record_keys(parsed, aliases=aliases)
                yield RawRecord(
                    line_number=line_number,
                    data=normalized,
                    renamed_columns=renamed,
                )
    except (OSError, UnicodeDecodeError) as exc:
        raise ReaderError(f"Failed to read JSONL {path}: {exc}") from exc


def read_records(
    path: str | Path,
    explicit_format: LogFormat | None = None,
    aliases: dict[str, str] | None = None,
    encoding: str = "utf-8-sig",
) -> Iterator[RawRecord]:
    file_path = Path(path)
    fmt = detect_format(file_path, explicit_format=explicit_format)

    if fmt is LogFormat.CSV:
        return read_csv_records(file_path, aliases=aliases, encoding=encoding)
    return read_jsonl_records(file_path, aliases=aliases, encoding=encoding)