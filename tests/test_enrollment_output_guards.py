"""Enrollment exports use complete snapshots and actual semesters of attendance."""
import csv

import pytest

from synthed.agents.persona import StudentPersona
from synthed.data_output.exporter import DataExporter
from synthed.data_output.oulad_exporter import OuladExporter
from synthed.pipeline import SynthEdPipeline
from synthed.pipeline_config import PipelineConfig
from synthed.simulation.engine import SimulationEngine
from synthed.simulation.enrollment import EnrollmentConfig, EnrollmentRoster
from synthed.simulation.environment import ODLEnvironment
from synthed.simulation.semester import MultiSemesterRunner
from synthed.simulation.statistics import course_outcome_summary, summary_statistics


@pytest.fixture
def enrollment_run():
    students = [StudentPersona(display_id="S-0001")]
    engine = SimulationEngine(ODLEnvironment(), seed=42, model_enrollment=True)
    records, states, network = engine.run(students)
    assert states[students[0].id].enrollment is not None
    # A generic roster can be one slice of a longer run. Its reporting
    # semester cannot be inferred in the absence of a complete history.
    return students, engine, records, EnrollmentRoster(states), network


def test_standalone_run_can_report_one_semester_without_a_history_argument(tmp_path):
    students = [StudentPersona(display_id="S-0001")]
    engine = SimulationEngine(ODLEnvironment(), seed=42)
    records, states, network = engine.run(students)
    assert engine.summary_statistics(states)["dropout_rate"] == float(next(iter(states.values())).has_dropped_out)
    DataExporter(str(tmp_path)).export_all(students, records, states, network)
    assert len(_rows(tmp_path / "enrollment_history.csv")) == 1


def test_pipeline_rejects_mismatched_engine_before_simulation(tmp_path, monkeypatch):
    output = tmp_path / "output"
    pipeline = SynthEdPipeline(config=PipelineConfig(model_enrollment=False, output_dir=str(output)))
    pipeline.engine = SimulationEngine(pipeline.environment, model_enrollment=True)
    monkeypatch.setattr(
        pipeline.factory, "generate_population", lambda **kwargs: pytest.fail("Population generation started"),
    )
    with pytest.raises(ValueError, match="model_enrollment"):
        pipeline.run(n_students=10)
    assert not output.exists()


def test_legacy_summaries_and_validation_reject_enrollment_states(enrollment_run):
    students, engine, _, states, network = enrollment_run
    with pytest.raises(ValueError, match="model_enrollment"):
        engine.summary_statistics(states)
    with pytest.raises(ValueError, match="model_enrollment"):
        summary_statistics(states)
    with pytest.raises(ValueError, match="model_enrollment"):
        network.network_statistics(states)
    pipeline = SynthEdPipeline(config=PipelineConfig(model_enrollment=False, output_dir=None))
    with pytest.raises(ValueError, match="model_enrollment"):
        pipeline._prepare_validation_data(students, states, network)


def test_legacy_consumers_check_the_history_even_with_unmarked_final_states(tmp_path, enrollment_run):
    students, _, records, history, network = enrollment_run
    _, states, _ = SimulationEngine(ODLEnvironment(), seed=42, model_enrollment=False).run(students)
    pipeline = SynthEdPipeline(config=PipelineConfig(model_enrollment=False, output_dir=None))
    with pytest.raises(ValueError, match="model_enrollment"):
        pipeline._prepare_validation_data(students, states, network, semester_states=[history])
    output = tmp_path / "output"
    exporter = DataExporter(str(output))
    with pytest.raises(ValueError, match="model_enrollment"):
        exporter.export_all(students, records, states, network, semester_states=[history])
    with pytest.raises(ValueError, match="model_enrollment"):
        exporter.export_outcomes(students, states, semester_states=[history])
    assert not output.exists()


@pytest.mark.parametrize("method", ["export_all", "export_outcomes", "export_weekly_engagement"])
def test_standard_export_fails_before_writing(tmp_path, enrollment_run, method):
    students, _, records, states, network = enrollment_run
    output = tmp_path / "output"
    exporter = DataExporter(str(output))
    args = (students, records, states, network) if method == "export_all" else (students, states)
    with pytest.raises(ValueError, match="model_enrollment"):
        getattr(exporter, method)(*args)
    assert not output.exists()


def _rows(path):
    with open(path, newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def test_oulad_accepts_one_term_and_rejects_an_empty_later_term(tmp_path, monkeypatch):
    students = [StudentPersona(display_id="S-0001")]
    engine = SimulationEngine(ODLEnvironment(), seed=42, model_enrollment=True)

    def final_week(ctx):
        if ctx.week == engine.env.total_weeks:
            ctx.state.dropout_phase = 5

    monkeypatch.setattr(engine.baulke, "on_post_peer_step", final_week)
    result = MultiSemesterRunner(engine, 2).run(students)
    first, gap = result.semester_results
    assert not gap.records and not gap.states
    paths = OuladExporter(str(tmp_path)).export_all(students, first.records, first.states, engine.env)
    assert len(paths) == 7
    assert {r["date_unregistration"] for r in _rows(paths["studentRegistration"])} == {""}
    assert "Withdrawn" not in {r["final_result"] for r in _rows(paths["studentInfo"])}
    output = tmp_path / "output"
    with pytest.raises(ValueError, match="TRACK-04"):
        OuladExporter(str(output)).export_all(students, result.all_records, result.final_states, engine.env)
    assert not output.exists()


def test_stale_academic_states_cannot_accompany_current_registration(tmp_path, monkeypatch):
    students = [StudentPersona(display_id="S-0001")]
    engine = SimulationEngine(ODLEnvironment(), seed=42, model_enrollment=True)

    def leave(ctx):
        if engine._weeks_elapsed == 15:
            ctx.state.dropout_phase = 5

    monkeypatch.setattr(engine.baulke, "on_post_peer_step", leave)
    first, last = MultiSemesterRunner(engine, 2).run(students).semester_results
    assert last.states[students[0].id].dropout_week == 15
    with pytest.raises(ValueError, match="last attended"):
        DataExporter(str(tmp_path)).export_outcomes(
            students, first.states, semester_states=[first.states, last.states],
            enrollment_history=[first.enrollment, last.enrollment],
        )
    assert not list(tmp_path.iterdir())


def test_export_separates_status_and_departure_events_across_gaps(tmp_path, monkeypatch):
    students = [StudentPersona(id=i, display_id=i) for i in ("back", "away", "ill", "early")]
    engine = SimulationEngine(ODLEnvironment(), seed=42, model_enrollment=True)

    def decide(ctx):
        if engine._weeks_elapsed == 1 and ctx.student.id == "early":
            ctx.state.dropout_phase = 5
        if engine._weeks_elapsed == 14:
            ctx.state.dropout_phase = 4
            ctx.state.perceived_cost_benefit = 0.20 if ctx.student.id == "away" else 0.50
        if engine._weeks_elapsed == 29 and ctx.student.id == "ill":
            ctx.state.dropout_phase = 5

    def illness(student, state, week, rng):
        if student.id != "ill" or engine._weeks_elapsed != 14:
            return False
        state.has_dropped_out = True
        state.dropout_week = week
        state.withdrawal_reason = "serious_illness"
        state.perceived_cost_benefit = 0.50
        return True

    monkeypatch.setattr(engine.baulke, "on_post_peer_step", decide)
    monkeypatch.setattr(engine.unavoidable_withdrawal, "check_withdrawal", illness)
    # Phase 4 leads to nonrenewal here. The draw itself is tested in test_break_rules.py.
    monkeypatch.setattr(engine, "_misses_registration", lambda student: True)
    result = MultiSemesterRunner(engine, 4, enrollment_config=EnrollmentConfig(removal_after=2)).run(students)
    terms = result.semester_results
    assert not terms[1].states
    paths = DataExporter(str(tmp_path)).export_all(
        students, result.all_records, result.final_states, result.final_network,
        semester_states=[t.states for t in terms], enrollment_history=[t.enrollment for t in terms],
        weeks_per_semester=engine.env.total_weeks,
    )
    rows = _rows(paths["enrollment_history"])
    assert len(rows) == 16
    history = {(r["student_id"], int(r["semester"])): r for r in rows}
    assert len(history) == len(rows)
    assert {k: (r["departure_reason"], r["departure_semester"]) for k, r in history.items()
            if r["departure_reason"] or r["departure_semester"]} == {
        ("back", 2): ("nonrenewal", "2"),
        ("away", 2): ("nonrenewal", "2"),
        ("away", 3): ("removal", "3"),
        ("ill", 1): ("serious_illness", "1"),
        ("ill", 3): ("behavioral_withdrawal", "3"),
        ("early", 1): ("behavioral_withdrawal", "1"),
    }
    assert history["back", 1]["pending_nonrenewal"] == "1"
    assert history["back", 2]["enrollment_status"] == "not_registered"
    assert history["back", 3]["returned"] == history["ill", 3]["returned"] == "1"
    assert history["ill", 3]["enrollment_status"] == "withdrawn"
    assert history["away", 4]["consecutive_misses"] == "2"
    outcomes = {r["student_id"]: r for r in _rows(paths["outcomes"])}
    assert {k: (r["enrollment_status"], r["has_dropped_out"], r["ever_left"])
            for k, r in outcomes.items()} == {
        "back": ("enrolled", "0", "1"), "away": ("removed", "1", "1"),
        "ill": ("withdrawn", "1", "1"), "early": ("withdrawn", "1", "1"),
    }
    assert outcomes["away"]["dropout_week"] == ""
    assert outcomes["away"]["courses_active_count"] == "0"
    attendance = {("back", 3), ("back", 4), ("ill", 3)} | {(s.id, 1) for s in students}
    assert {(r["student_id"], int(r["semester"])) for r in _rows(paths["course_outcomes"])} == attendance
    assert all((r["student_id"], (int(r["week"]) - 1) // 14 + 1) in attendance
               for r in _rows(paths["interactions"]))
    weekly = {r["student_id"]: r for r in _rows(paths["weekly_engagement"])}
    assert all(weekly["back"][f"week_{w}"] == "" for w in range(15, 29))
    assert weekly["back"]["week_29"] and weekly["back"]["week_56"]
    assert all(weekly["away"][f"week_{w}"] == "" for w in range(15, 57))


@pytest.mark.parametrize("missing", [[], [{}], [None]])
def test_incomplete_snapshots_fail_before_export(tmp_path, enrollment_run, missing):
    students, _, records, states, network = enrollment_run
    output = tmp_path / "output"
    with pytest.raises(ValueError, match="enrollment_history"):
        DataExporter(str(output)).export_all(students, records, states, network, enrollment_history=missing)
    assert not output.exists()


def test_multiterm_final_states_are_not_an_attendance_snapshot(tmp_path, monkeypatch):
    students = [StudentPersona(display_id="S-0001")]
    engine = SimulationEngine(ODLEnvironment(), seed=42, model_enrollment=True)
    monkeypatch.setattr(engine.baulke, "on_post_peer_step", lambda ctx: None)
    result = MultiSemesterRunner(engine, 2).run(students)
    output = tmp_path / "output"
    with pytest.raises(ValueError, match="semester_states"):
        DataExporter(str(output)).export_outcomes(
            students, result.final_states, enrollment_history=[result.semester_results[0].enrollment],
        )
    assert not output.exists()


@pytest.mark.parametrize("length", [1, 14.5])
def test_invalid_semester_length_stops_before_export(tmp_path, monkeypatch, length):
    students = [StudentPersona(display_id="S-0001")]
    engine = SimulationEngine(ODLEnvironment(), seed=42, model_enrollment=True)
    monkeypatch.setattr(engine.baulke, "on_post_peer_step", lambda ctx: None)
    result = MultiSemesterRunner(engine, 2).run(students)
    output = tmp_path / "output"
    with pytest.raises(ValueError, match="weeks_per_semester"):
        DataExporter(str(output)).export_all(
            students, result.all_records, result.final_states,
            semester_states=[t.states for t in result.semester_results],
            enrollment_history=[t.enrollment for t in result.semester_results],
            weeks_per_semester=length,
        )
    assert not output.exists()


def test_disabled_export_warns_and_leaves_an_existing_history_alone(tmp_path):
    students = [StudentPersona(display_id="S-0001")]
    records, states, network = SimulationEngine(ODLEnvironment(), seed=42, model_enrollment=False).run(students)
    stale = tmp_path / "enrollment_history.csv"
    stale.write_bytes(b"previous results")
    with pytest.warns(UserWarning, match="enrollment_history.csv"):
        paths = DataExporter(str(tmp_path)).export_all(students, records, states, network)
    assert "enrollment_history" not in paths
    assert stale.read_bytes() == b"previous results"
    assert {"enrollment_status", "ever_left"}.isdisjoint(_rows(paths["outcomes"])[0])


def test_direct_course_export_checks_every_term_before_creating_output(tmp_path, enrollment_run):
    students, _, _, states, _ = enrollment_run
    _, legacy, _ = SimulationEngine(ODLEnvironment(), seed=42, model_enrollment=False).run(students)
    output = tmp_path / "output"
    with pytest.raises(ValueError, match="model_enrollment"):
        DataExporter(str(output)).export_course_outcomes(students, [legacy, states])
    assert not output.exists()


def test_direct_course_export_preserves_an_existing_file(tmp_path, enrollment_run):
    students, _, _, states, _ = enrollment_run
    path = tmp_path / "course_outcomes.csv"
    path.write_bytes(b"previous results")
    with pytest.raises(ValueError, match="model_enrollment"):
        DataExporter(str(tmp_path)).export_course_outcomes(students, [states])
    assert path.read_bytes() == b"previous results"


def test_per_course_statistics_still_count_actual_registrations(enrollment_run):
    _, _, _, states, _ = enrollment_run
    expected = sum(len(s.courses_enrolled) for s in states.values())
    assert course_outcome_summary([states])["total"]["enrollments"] == expected
