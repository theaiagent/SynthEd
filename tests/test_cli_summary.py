"""The command-line summary reports the number of exported files as files."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

import pytest

_SCRIPT = Path(__file__).resolve().parents[1] / "run_pipeline.py"


@pytest.mark.parametrize(("options", "expected"), [((), 4), (("--oulad",), 11)])
def test_summary_counts_the_exported_csv_files(tmp_path, options, expected):
    output = tmp_path / "out"
    # These two settings of the calling shell would change what the script runs.
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONWARNINGS", "PYTHONSAFEPATH")}

    result = subprocess.run(
        [sys.executable, str(_SCRIPT), "--n", "30", "--seed", "42",
         "--output", str(output), *options],
        cwd=tmp_path, env=env, capture_output=True, text=True, timeout=120,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert len(list(output.rglob("*.csv"))) == expected
    assert f"  Exported CSV files: {expected}" in result.stdout.splitlines()
    assert "files exported" not in result.stdout
