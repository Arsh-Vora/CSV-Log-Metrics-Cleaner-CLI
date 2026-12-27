from __future__ import annotations

from pathlib import Path
import pytest

from log_cleaner.models import SchemaSpec


@pytest.fixture()
def sample_schema() -> SchemaSpec:
    return SchemaSpec(
        required_columns=("step", "loss"),
        numeric_columns=("loss", "acc"),
        integer_columns=("step",),
        range_bounds={"loss": (0.0, None), "acc": (0.0, 1.0)},
        aliases={"val_loss": "loss", "accuracy": "acc"},
    )


@pytest.fixture()
def messy_csv_file(tmp_path: Path) -> Path:
    path = tmp_path / "train.csv"
    path.write_text(
        "Step,Val_Loss,Accuracy\n"
        "1,0.9,0.5\n"
        "2,nan,0.6\n"
        "3,0.4,1.5\n"
        "4,0.3,0.8,extra\n",
        encoding="utf-8",
    )
    return path


@pytest.fixture()
def messy_jsonl_file(tmp_path: Path) -> Path:
    path = tmp_path / "train.jsonl"
    path.write_text(
        '{"step": 1, "loss": 0.8, "acc": 0.7}\n'
        '{"step": 2, "loss": "inf", "acc": 0.75}\n'
        'not-json-at-all\n'
        '{"step": 3, "loss": 0.2, "acc": 0.9}\n',
        encoding="utf-8",
    )
    return path