"""Standard interactions CSV: a score cell is present for scored event types, including zero."""

from __future__ import annotations

import csv
from unittest.mock import Mock

import pytest

from synthed.agents.factory import StudentFactory
from synthed.agents.persona import StudentPersona
from synthed.data_output.exporter import DataExporter
from synthed.simulation.engine import SimulationEngine
from synthed.simulation.environment import ODLEnvironment
from synthed.simulation.grading import GradingConfig
from synthed.simulation.state import InteractionRecord, SimulationState

_COLUMNS = [
    "student_id", "display_id", "week", "course_id", "interaction_type",
    "timestamp_offset_hours", "duration_minutes", "quality_score", "device",
    "is_late", "exam_type", "post_length",
]


def _rows(path: str) -> list[dict[str, str]]:
    with open(path, encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


@pytest.mark.parametrize(
    ("kind", "quality", "expected"),
    [
        ("assignment_submit", 0.0, "0.0"), ("exam", 0.0, "0.0"),
        ("forum_post", 0.0, "0.0"), ("exam", 0.5, "0.5"),
        ("exam", 1.0, "1.0"), ("lms_login", 0.0, ""),
        ("forum_read", 0.8, ""), ("live_session", 0.8, ""),
        ("custom_event", 0.8, ""),
    ],
)
def test_score_presence_follows_event_type(tmp_path, kind, quality, expected):
    record = InteractionRecord("student", 3, "CS101", kind, quality_score=quality)

    rows = _rows(DataExporter(str(tmp_path)).export_interactions([record]))

    assert len(rows) == 1
    assert rows[0]["quality_score"] == expected


def test_real_late_assignment_zero_survives_csv(tmp_path):
    env = ODLEnvironment()
    engine = SimulationEngine(env, grading_config=GradingConfig(late_penalty=1.0))
    student = StudentPersona(time_management=0.0)
    state = SimulationState(student.id)
    rng = Mock()
    # Fixed draws select the "submitted" branch and then the "late" branch.
    rng.random.side_effect = [0.0, 1.0]
    rng.normal.return_value = 0.5
    engine.rng = rng

    records = engine._sim_assignment(student, state, env.courses[0], 1.0, 3)

    assert len(records) == 1
    assert records[0].metadata["is_late"] is True
    assert records[0].quality_score == 0.0
    row = _rows(DataExporter(str(tmp_path)).export_interactions(records))[0]
    assert row["quality_score"] == "0.0"


def test_zero_scores_count_in_the_mean(tmp_path):
    records = [
        InteractionRecord("student", 3, "CS101", kind, quality_score=quality)
        for kind, quality in (
            ("assignment_submit", 0.0), ("exam", 0.0), ("exam", 0.5),
            ("lms_login", 0.0), ("forum_read", 0.0),
        )
    ]

    rows = _rows(DataExporter(str(tmp_path)).export_interactions(records))
    values = [float(row["quality_score"]) for row in rows if row["quality_score"]]

    assert values == [0.0, 0.0, 0.5]
    assert sum(values) / len(values) == pytest.approx(1 / 6)


def test_forum_post_zero_is_a_score_and_forum_read_zero_is_blank(tmp_path):
    records = [
        InteractionRecord("student", 3, "CS101", kind, quality_score=0.0)
        for kind in ("forum_post", "forum_read")
    ]

    rows = _rows(DataExporter(str(tmp_path)).export_interactions(records))

    assert [(row["interaction_type"], row["quality_score"]) for row in rows] == [
        ("forum_post", "0.0"), ("forum_read", ""),
    ]


def test_empty_records_write_header_only(tmp_path):
    path = DataExporter(str(tmp_path)).export_interactions([])

    with open(path, encoding="utf-8", newline="") as handle:
        assert handle.readline().strip().split(",") == _COLUMNS
    assert _rows(path) == []


def test_display_id_and_other_cells_are_unchanged(tmp_path):
    record = InteractionRecord(
        "student-a", 7, "CS101", "exam",
        timestamp_offset_hours=12.345, duration_minutes=90.0, quality_score=0.0,
        metadata={"exam_type": "midterm", "device": "laptop"},
    )
    exporter = DataExporter(str(tmp_path))

    rows = _rows(exporter.export_interactions([record], display_id_map={"student-a": "S-0001"}))

    assert rows == [{
        "student_id": "student-a", "display_id": "S-0001", "week": "7",
        "course_id": "CS101", "interaction_type": "exam",
        "timestamp_offset_hours": str(round(12.345, 2)), "duration_minutes": "90.0",
        "quality_score": "0.0", "device": "laptop", "is_late": "",
        "exam_type": "midterm", "post_length": "",
    }]
    assert _rows(exporter.export_interactions([record]))[0]["display_id"] == ""


@pytest.mark.parametrize("seed", [42, 7, 123])
def test_real_run_writes_a_score_for_every_scored_event_only(tmp_path, seed):
    scored_types = {"assignment_submit", "exam", "forum_post"}
    students = StudentFactory(seed=seed).generate_population(n=30)
    records, _, _ = SimulationEngine(environment=ODLEnvironment(), seed=seed).run(students)

    rows = _rows(DataExporter(str(tmp_path)).export_interactions(records))

    for row in rows:
        assert (row["quality_score"] != "") == (row["interaction_type"] in scored_types)
    cells = [row["quality_score"] for row in rows if row["quality_score"] != ""]
    scored = [r.quality_score for r in records if r.interaction_type in scored_types]
    assert len(cells) == len(scored)
    assert [float(cell) for cell in cells] == scored
