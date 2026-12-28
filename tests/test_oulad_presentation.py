"""Presentation provenance in the single-term pipeline report (#257)."""

from __future__ import annotations

import csv
import datetime
import json
from pathlib import Path
from unittest.mock import patch

import pytest

from synthed.pipeline import SynthEdPipeline
from synthed.pipeline_config import PipelineConfig


@pytest.mark.parametrize("date, name, code", [
    (datetime.date(2026, 12, 15), "Fall 2026", "2026J"),
    (datetime.date(2027, 3, 15), "Spring 2027", "2027B"),
    (datetime.date(2027, 6, 15), "Summer 2027", "2027B"),
])
def test_report_identifies_the_actual_presentation_and_supports_replay(tmp_path, date, name, code):
    with patch("synthed.simulation.environment.datetime") as clock:
        clock.date.today.return_value = date
        config = PipelineConfig(model_enrollment=True, output_dir=str(tmp_path), export_oulad=True)
    report = SynthEdPipeline(config).run(n_students=12)
    saved = json.loads(Path(report["report_path"]).read_text(encoding="utf-8"))
    assert saved["config"] == report["config"]
    assert saved["config"]["semester_name"] == name
    assert saved["config"]["code_presentation"] == code
    tables = report["exported_files"]["oulad"]
    for table, path in tables.items():
        if table != "studentAssessment":
            with open(path, encoding="utf-8", newline="") as handle:
                assert {row["code_presentation"] for row in csv.DictReader(handle)} == {code}

    # Replay on a different date with the recorded name and the same settings.
    with patch("synthed.simulation.environment.datetime") as clock:
        clock.date.today.return_value = datetime.date(2030, 1, 1)
        settings = config.to_dict()
        settings["output_dir"] = str(tmp_path / "replay")
        settings["environment"]["semester_name"] = saved["config"]["semester_name"]
        other = PipelineConfig.from_dict(settings)
    replay = SynthEdPipeline(other).run(n_students=saved["config"]["n_students"])
    for table, path in replay["exported_files"]["oulad"].items():
        assert Path(path).read_bytes() == Path(tables[table]).read_bytes()


@pytest.mark.parametrize("enrollment, oulad", [(False, True), (True, False)])
def test_legacy_reports_and_runs_without_an_export_keep_their_keys(tmp_path, enrollment, oulad):
    config = PipelineConfig(
        model_enrollment=enrollment, output_dir=str(tmp_path), export_oulad=oulad,
    )
    report = SynthEdPipeline(config).run(n_students=12)
    assert {"semester_name", "code_presentation"}.isdisjoint(report["config"])
