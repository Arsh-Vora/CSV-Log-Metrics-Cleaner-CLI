from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from log_cleaner.exceptions import SchemaValidationError
from log_cleaner.models import IssueSeverity, SchemaSpec, ValidationIssue
from log_cleaner.readers import RawRecord

_MISSING_TOKENS = frozenset({"", "na", "n/a", "null", "none", "nil"})
_NAN_TOKENS = frozenset({"nan", "-nan", "+nan"})
_POS_INF_TOKENS = frozenset({"inf", "+inf", "infinity", "+infinity"})
_NEG_INF_TOKENS = frozenset({"-inf", "-infinity"})


@dataclass(slots=True)
class ValidationResult:
    line_number: int
    data: dict[str, Any]
    issues: list[ValidationIssue]
    renamed_columns: dict[str, str]
    is_malformed: bool = False

    @property
    def has_errors(self) -> bool:
        return any(issue.severity is IssueSeverity.ERROR for issue in self.issues)


def is_missing_or_non_finite_value(value: Any) -> tuple[bool, str | None]:
    """Return (is_special, reason_code) for None, blank strings, NaN, or +/-inf."""
    if value is None:
        return True, "MISSING"

    if isinstance(value, bool):
        return False, None

    if isinstance(value, int):
        return False, None

    if isinstance(value, float):
        if math.isnan(value):
            return True, "NAN"
        if math.isinf(value):
            return True, "INF"
        return False, None

    if isinstance(value, str):
        token = value.strip().lower()
        if token in _MISSING_TOKENS:
            return True, "MISSING"
        if token in _NAN_TOKENS:
            return True, "NAN"
        if token in _POS_INF_TOKENS or token in _NEG_INF_TOKENS:
            return True, "INF"

    return False, None


def _coerce_int(value: Any) -> tuple[bool, int | None]:
    if isinstance(value, bool):
        return False, None
    if isinstance(value, int):
        return True, value
    if isinstance(value, float):
        if not math.isfinite(value) or not value.is_integer():
            return False, None
        return True, int(value)
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return False, None
        try:
            return True, int(text)
        except ValueError:
            return False, None
    return False, None


def _coerce_float(value: Any) -> tuple[bool, float | None]:
    if isinstance(value, bool):
        return False, None
    if isinstance(value, (int, float)):
        num = float(value)
        if not math.isfinite(num):
            return False, None
        return True, num
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return False, None
        try:
            num = float(text)
        except ValueError:
            return False, None
        if not math.isfinite(num):
            return False, None
        return True, num
    return False, None


class LogValidator:
    def __init__(self, schema: SchemaSpec) -> None:
        self.schema = schema
        self._required_checked = False
        self._required_set = set(schema.required_columns)
        self._numeric_set = set(schema.numeric_columns)
        self._integer_set = set(schema.integer_columns)

    def check_required_columns(self, columns: set[str], line_number: int = 1) -> list[ValidationIssue]:
        missing = sorted(self._required_set - columns)
        if not missing:
            return []
        return [
            ValidationIssue(
                line_number=line_number,
                column=col,
                severity=IssueSeverity.ERROR,
                code="MISSING_REQUIRED_COLUMN",
                message=f"Missing required column '{col}'",
            )
            for col in missing
        ]

    def validate_record(self, record: RawRecord) -> ValidationResult:
        assert record.line_number >= 1, "Record line_number must be 1-based"
        issues: list[ValidationIssue] = []

        if record.malformed:
            issues.append(
                ValidationIssue(
                    line_number=record.line_number,
                    column=None,
                    severity=IssueSeverity.ERROR,
                    code="MALFORMED_RECORD",
                    message=record.error or "Malformed log record",
                    raw_value=record.raw_line,
                )
            )
            return ValidationResult(
                line_number=record.line_number,
                data=dict(record.data),
                issues=issues,
                renamed_columns=dict(record.renamed_columns),
                is_malformed=True,
            )

        data = dict(record.data)

        if not self._required_checked:
            self._required_checked = True
            missing_issues = self.check_required_columns(set(data.keys()), record.line_number)
            if missing_issues:
                raise SchemaValidationError(
                    "; ".join(issue.message for issue in missing_issues),
                    issues=missing_issues,
                )

        expected_columns = self._required_set | self._numeric_set | self._integer_set | set(self.schema.range_bounds.keys())
        if not self.schema.allow_extra_columns and expected_columns:
            extra_cols = sorted(set(data.keys()) - expected_columns)
            for col in extra_cols:
                issues.append(
                    ValidationIssue(
                        line_number=record.line_number,
                        column=col,
                        severity=IssueSeverity.WARNING,
                        code="EXTRA_COLUMN",
                        message=f"Unexpected extra column '{col}'",
                        raw_value=data[col],
                    )
                )

        for col in sorted(self._required_set):
            if col not in data:
                issues.append(
                    ValidationIssue(
                        line_number=record.line_number,
                        column=col,
                        severity=IssueSeverity.ERROR,
                        code="MISSING_REQUIRED_VALUE",
                        message=f"Required column '{col}' absent on row",
                    )
                )

        for col, raw_val in list(data.items()):
            is_special, special_code = is_missing_or_non_finite_value(raw_val)
            if is_special:
                data[col] = None
                severity = IssueSeverity.WARNING if special_code == "MISSING" else IssueSeverity.ERROR
                issues.append(
                    ValidationIssue(
                        line_number=record.line_number,
                        column=col,
                        severity=severity,
                        code=special_code or "NON_FINITE",
                        message=f"Column '{col}' has {special_code.lower()} value",
                        raw_value=raw_val,
                    )
                )
                continue

            if col in self._integer_set:
                ok, coerced = _coerce_int(raw_val)
                if not ok:
                    issues.append(
                        ValidationIssue(
                            line_number=record.line_number,
                            column=col,
                            severity=IssueSeverity.ERROR,
                            code="INVALID_INT",
                            message=f"Column '{col}' expected integer",
                            raw_value=raw_val,
                        )
                    )
                else:
                    data[col] = coerced
            elif col in self._numeric_set:
                ok, coerced_float = _coerce_float(raw_val)
                if not ok:
                    issues.append(
                        ValidationIssue(
                            line_number=record.line_number,
                            column=col,
                            severity=IssueSeverity.ERROR,
                            code="INVALID_FLOAT",
                            message=f"Column '{col}' expected finite float",
                            raw_value=raw_val,
                        )
                    )
                else:
                    data[col] = coerced_float

            bounds = self.schema.range_bounds.get(col)
            if bounds is not None and isinstance(data[col], (int, float)) and not isinstance(data[col], bool):
                low, high = bounds
                val = float(data[col])
                if low is not None and val < low:
                    issues.append(
                        ValidationIssue(
                            line_number=record.line_number,
                            column=col,
                            severity=IssueSeverity.ERROR,
                            code="OUT_OF_RANGE_LOW",
                            message=f"Column '{col}' value {val} below minimum {low}",
                            raw_value=raw_val,
                        )
                    )
                if high is not None and val > high:
                    issues.append(
                        ValidationIssue(
                            line_number=record.line_number,
                            column=col,
                            severity=IssueSeverity.ERROR,
                            code="OUT_OF_RANGE_HIGH",
                            message=f"Column '{col}' value {val} above maximum {high}",
                            raw_value=raw_val,
                        )
                    )

        return ValidationResult(
            line_number=record.line_number,
            data=data,
            issues=issues,
            renamed_columns=dict(record.renamed_columns),
            is_malformed=False,
        )