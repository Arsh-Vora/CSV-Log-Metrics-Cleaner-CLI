from __future__ import annotations

from pathlib import Path
import pytest

from log_cleaner.cleaner import LogCleaner
from log_cleaner.exceptions import StrictPolicyError
from log_cleaner.models import CleanerConfig, NanPolicy, SchemaSpec
from log_cleaner.readers import read_records


def test_cleaner_flag_policy_keeps_and_tracks_metrics(messy_csv_file: Path, sample_schema: SchemaSpec, tmp_path: Path) -> None:
    config = CleanerConfig(
        input_path=messy_csv_file,
        output_dir=tmp_path / "out",
        schema=sample_schema,
        nan_policy=NanPolicy.FLAG,
    )
    cleaner = LogCleaner(config)
    records = list(cleaner.clean_stream(read_records(messy_csv_file, aliases=sample_schema.aliases)))

    assert cleaner.summary.total_rows_read == 4
    assert cleaner.summary.flagged_rows_count >= 1
    assert any(r.flagged for r in records)


def test_cleaner_drop_policy_quarantines_nan(messy_csv_file: Path, sample_schema: SchemaSpec, tmp_path: Path) -> None:
    config = CleanerConfig(
        input_path=messy_csv_file,
        output_dir=tmp_path / "out",
        schema=sample_schema,
        nan_policy=NanPolicy.DROP,
    )
    cleaner = LogCleaner(config)
    records = list(cleaner.clean_stream(read_records(messy_csv_file, aliases=sample_schema.aliases)))

    assert cleaner.summary.dropped_nan_cells >= 1
    assert any(r.quarantined for r in records)


def test_cleaner_strict_policy_aborts(messy_csv_file: Path, sample_schema: SchemaSpec, tmp_path: Path) -> None:
    config = CleanerConfig(
        input_path=messy_csv_file,
        output_dir=tmp_path / "out",
        schema=sample_schema,
        nan_policy=NanPolicy.STRICT,
    )
    cleaner = LogCleaner(config)
    with pytest.raises(StrictPolicyError):
        list(cleaner.clean_stream(read_records(messy_csv_file, aliases=sample_schema.aliases)))