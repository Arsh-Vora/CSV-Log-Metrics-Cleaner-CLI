from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any


class NanPolicy(str, Enum):
    DROP = "drop"
    FLAG = "flag"
    STRICT = "strict"


class IssueSeverity(str, Enum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


@dataclass(slots=True)
class ValidationIssue:
    line_number: int
    column: str | None
    severity: IssueSeverity
    code: str
    message: str
    raw_value: Any = None


@dataclass(slots=True)
class SchemaSpec:
    required_columns: tuple[str, ...] = ()
    numeric_columns: tuple[str, ...] = ()
    integer_columns: tuple[str, ...] = ()
    range_bounds: dict[str, tuple[float | None, float | None]] = field(default_factory=dict)
    allow_extra_columns: bool = True
    aliases: dict[str, str] = field(default_factory=dict)


@dataclass(slots=True)
class CleanerConfig:
    input_path: Path
    output_dir: Path
    schema: SchemaSpec = field(default_factory=SchemaSpec)
    nan_policy: NanPolicy = NanPolicy.FLAG
    strict: bool = False
    dry_run: bool = False
    deduplicate_by: tuple[str, ...] = ()


@dataclass(slots=True)
class CleanedRecord:
    line_number: int
    data: dict[str, Any]
    flagged: bool = False
    quarantined: bool = False
    issues: list[ValidationIssue] = field(default_factory=list)
    renamed_columns: dict[str, str] = field(default_factory=dict)


@dataclass(slots=True)
class MetricSummary:
    count: int = 0
    nan_count: int = 0
    min_value: float | None = None
    max_value: float | None = None
    sum_value: float = 0.0
    latest_value: float | None = None

    @property
    def mean_value(self) -> float | None:
        if self.count == 0:
            return None
        return self.sum_value / self.count


@dataclass(slots=True)
class RunSummary:
    total_rows_read: int = 0
    malformed_rows_read: int = 0
    cleaned_rows_written: int = 0
    quarantined_rows_written: int = 0
    flagged_rows_count: int = 0
    duplicate_rows_skipped: int = 0
    dropped_nan_cells: int = 0
    flagged_nan_cells: int = 0
    renamed_columns: dict[str, str] = field(default_factory=dict)
    metric_summaries: dict[str, MetricSummary] = field(default_factory=dict)
    issues: list[ValidationIssue] = field(default_factory=list)
    elapsed_seconds: float = 0.0