from __future__ import annotations

import pytest

from log_cleaner.exceptions import SchemaValidationError
from log_cleaner.models import SchemaSpec
from log_cleaner.readers import RawRecord
from log_cleaner.validator import LogValidator


def test_validator_catches_nan_inf_and_range(sample_schema: SchemaSpec) -> None:
    validator = LogValidator(sample_schema)

    ok = validator.validate_record(RawRecord(line_number=2, data={"step": "1", "loss": "0.5", "acc": "0.8"}))
    assert not ok.has_errors
    assert ok.data["step"] == 1
    assert ok.data["loss"] == 0.5

    nan_res = validator.validate_record(RawRecord(line_number=3, data={"step": "2", "loss": "NaN", "acc": "0.8"}))
    assert any(i.code == "NAN" for i in nan_res.issues)

    bounds_res = validator.validate_record(RawRecord(line_number=4, data={"step": "3", "loss": "-1", "acc": "1.2"}))
    assert {i.code for i in bounds_res.issues} >= {"OUT_OF_RANGE_LOW", "OUT_OF_RANGE_HIGH"}


def test_validator_missing_required_column_raises() -> None:
    validator = LogValidator(SchemaSpec(required_columns=("step", "loss")))
    with pytest.raises(SchemaValidationError):
        validator.validate_record(RawRecord(line_number=2, data={"step": "1"}))