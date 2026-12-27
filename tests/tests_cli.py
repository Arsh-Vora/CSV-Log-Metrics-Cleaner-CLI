from __future__ import annotations

from pathlib import Path
from log_cleaner.cli import main


def test_cli_writes_outputs_and_summary(messy_jsonl_file: Path, tmp_path: Path) -> None:
    out_dir = tmp_path / "artifacts"
    code = main(
        [
            str(messy_jsonl_file),
            "-o",
            str(out_dir),
            "--required",
            "step,loss",
            "--numeric",
            "loss,acc",
            "--integers",
            "step",
            "--nan-policy",
            "flag",
        ]
    )
    assert code == 0
    assert (out_dir / "cleaned.jsonl").exists()
    assert (out_dir / "quarantine.jsonl").exists()
    assert (out_dir / "summary.json").exists()
    assert (out_dir / "summary.md").exists()


def test_cli_missing_input_returns_exit_2(tmp_path: Path) -> None:
    code = main([str(tmp_path / "nope.jsonl"), "-o", str(tmp_path / "artifacts")])
    assert code == 2