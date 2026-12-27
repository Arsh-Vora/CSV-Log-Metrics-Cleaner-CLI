from __future__ import annotations

from pathlib import Path
import pytest

from log_cleaner.readers import LogFormat, ReaderError, detect_format, read_records


def test_detect_format_and_read_csv(messy_csv_file: Path, sample_schema) -> None:
    assert detect_format(messy_csv_file) is LogFormat.CSV
    records = list(read_records(messy_csv_file, aliases=sample_schema.aliases))
    assert len(records) == 4
    assert records[0].data == {"step": "1", "loss": "0.9", "acc": "0.5"}
    assert records[3].malformed is True


def test_read_jsonl_preserves_malformed_line_number(messy_jsonl_file: Path) -> None:
    records = list(read_records(messy_jsonl_file))
    assert len(records) == 4
    assert records[2].malformed is True
    assert records[2].line_number == 3


def test_missing_file_raises_reader_error(tmp_path: Path) -> None:
    with pytest.raises(ReaderError):
        list(read_records(tmp_path / "missing.csv"))