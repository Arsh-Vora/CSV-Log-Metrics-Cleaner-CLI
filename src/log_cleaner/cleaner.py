from __future__ import annotations

import math
import time
from collections.abc import Iterable, Iterator
from typing import Any

from log_cleaner.exceptions import StrictPolicyError
from log_cleaner.models import (
    CleanedRecord,
    CleanerConfig,
    IssueSeverity,
    MetricSummary,
    NanPolicy,
    RunSummary,
    ValidationIssue,
)
from log_cleaner.readers import RawRecord
from log_cleaner.validator import LogValidator

_NAN_OR_MISSING_CODES = frozenset({"MISSING", "NAN", "INF"})


class LogCleaner:
    def __init__(self, config: CleanerConfig, validator: LogValidator | None = None) -> None:
        self.config = config
        self.validator = validator or LogValidator(config.schema)
        self.summary = RunSummary()
        self._seen_keys: set[tuple[Any, ...]] = set()
        self._numeric_targets = set(config.schema.numeric_columns) | set(config.schema.integer_columns)

    def _record_renamed_columns(self, renamed: dict[str, str]) -> None:
        for src, dst in renamed.items():
            self.summary.renamed_columns.setdefault(src, dst)

    def _update_metric_summaries(self, row: dict[str, Any], nan_columns: set[str]) -> None:
        for col in sorted(self._numeric_targets):
            summary = self.summary.metric_summaries.setdefault(col, MetricSummary())
            if col in nan_columns:
                summary.nan_count += 1
                continue

            val = row.get(col)
            if isinstance(val, bool) or not isinstance(val, (int, float)):
                continue
            num = float(val)
            if not math.isfinite(num):
                summary.nan_count += 1
                continue

            summary.count += 1
            summary.sum_value += num
            summary.latest_value = num
            if summary.min_value is None or num < summary.min_value:
                summary.min_value = num
            if summary.max_value is None or num > summary.max_value:
                summary.max_value = num

    def _is_duplicate(self, row: dict[str, Any]) -> bool:
        dedup_cols = self.config.deduplicate_by
        if not dedup_cols:
            return False
        key = tuple(row.get(col) for col in dedup_cols)
        if key in self._seen_keys:
            return True
        self._seen_keys.add(key)
        return False

    def _apply_nan_policy(
        self,
        data: dict[str, Any],
        issues: list[ValidationIssue],
        line_number: int,
    ) -> tuple[dict[str, Any] | None, bool, bool, set[str]]:
        """Return (cleaned_data_or_None, flagged, quarantined, nan_columns)."""
        nan_issues = [i for i in issues if i.code in _NAN_OR_MISSING_CODES and i.column]
        nan_columns = {i.column for i in nan_issues if i.column is not None}

        if not nan_issues:
            return data, False, False, nan_columns

        policy = self.config.nan_policy
        if policy is NanPolicy.STRICT:
            raise StrictPolicyError(
                f"NaN/missing values encountered on line {line_number} under strict policy",
                issues=nan_issues,
            )

        if policy is NanPolicy.DROP:
            self.summary.dropped_nan_cells += len(nan_issues)
            return None, False, True, nan_columns

        # NanPolicy.FLAG: keep row, record flags, and attach a boolean flag field.
        self.summary.flagged_nan_cells += len(nan_issues)
        flagged_data = dict(data)
        flagged_data["_nan_flagged"] = True
        flagged_data["_nan_columns"] = sorted(nan_columns)
        return flagged_data, True, False, nan_columns

    def clean_stream(self, records: Iterable[RawRecord]) -> Iterator[CleanedRecord]:
        start_time = time.perf_counter()
        try:
            for record in records:
                self.summary.total_rows_read += 1
                self._record_renamed_columns(record.renamed_columns)

                validation = self.validator.validate_record(record)
                self.summary.issues.extend(validation.issues)

                if validation.is_malformed:
                    self.summary.malformed_rows_read += 1
                    if self.config.strict:
                        raise StrictPolicyError(
                            f"Malformed record on line {record.line_number} in strict mode",
                            issues=validation.issues,
                        )
                    self.summary.quarantined_rows_written += 1
                    yield CleanedRecord(
                        line_number=record.line_number,
                        data=validation.data,
                        flagged=False,
                        quarantined=True,
                        issues=validation.issues,
                        renamed_columns=validation.renamed_columns,
                    )
                    continue

                if validation.has_errors and self.config.strict:
                    raise StrictPolicyError(
                        f"Validation errors on line {record.line_number} in strict mode",
                        issues=validation.issues,
                    )

                cleaned_data, flagged, quarantined_by_nan, nan_cols = self._apply_nan_policy(
                    validation.data,
                    validation.issues,
                    record.line_number,
                )

                if quarantined_by_nan or cleaned_data is None:
                    self.summary.quarantined_rows_written += 1
                    yield CleanedRecord(
                        line_number=record.line_number,
                        data=validation.data,
                        flagged=False,
                        quarantined=True,
                        issues=validation.issues,
                        renamed_columns=validation.renamed_columns,
                    )
                    continue

                if self._is_duplicate(cleaned_data):
                    self.summary.duplicate_rows_skipped += 1
                    continue

                if flagged:
                    self.summary.flagged_rows_count += 1

                self._update_metric_summaries(cleaned_data, nan_cols)
                self.summary.cleaned_rows_written += 1
                yield CleanedRecord(
                    line_number=record.line_number,
                    data=cleaned_data,
                    flagged=flagged,
                    quarantined=False,
                    issues=validation.issues,
                    renamed_columns=validation.renamed_columns,
                )
        finally:
            self.summary.elapsed_seconds = time.perf_counter() - start_time