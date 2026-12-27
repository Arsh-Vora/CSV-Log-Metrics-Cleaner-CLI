from __future__ import annotations

from log_cleaner.models import ValidationIssue


class LogCleanerError(Exception):
    """Base exception for all log-cleaner errors."""


class SchemaValidationError(LogCleanerError):
    """Raised when required columns or schema constraints are violated."""

    def __init__(self, message: str, issues: list[ValidationIssue] | None = None) -> None:
        super().__init__(message)
        self.issues: list[ValidationIssue] = issues or []


class StrictPolicyError(LogCleanerError):
    """Raised when --strict mode aborts due to validation or NaN policy issues."""

    def __init__(self, message: str, issues: list[ValidationIssue] | None = None) -> None:
        super().__init__(message)
        self.issues: list[ValidationIssue] = issues or []


class OutputWriteError(LogCleanerError):
    """Raised when cleaned records, quarantine logs, or reports cannot be written."""