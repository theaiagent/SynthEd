"""Legacy dropout consumers reject enrollment-aware states before producing output."""
import pytest

from synthed.agents.persona import StudentPersona
from synthed.data_output.exporter import DataExporter
from synthed.data_output.oulad_exporter import OuladExporter
from synthed.pipeline import SynthEdPipeline
from synthed.pipeline_config import PipelineConfig
from synthed.simulation.engine import SimulationEngine
from synthed.simulation.environment import ODLEnvironment
from synthed.simulation.statistics import course_outcome_summary, summary_statistics


@pytest.fixture
def enrollment_run():
    students = [StudentPersona(display_id="S-0001")]
    engine = SimulationEngine(ODLEnvironment(), seed=42, model_enrollment=True)
    records, states, network = engine.run(students)
    assert states[students[0].id].enrollment is not None
    return students, engine, records, states, network


def test_pipeline_refuses_unsupported_reports_before_simulation(tmp_path, monkeypatch):
    output = tmp_path / "output"
    pipeline = SynthEdPipeline(config=PipelineConfig(output_dir=str(output)))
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
    pipeline = SynthEdPipeline(config=PipelineConfig(output_dir=None))
    with pytest.raises(ValueError, match="model_enrollment"):
        pipeline._prepare_validation_data(students, states, network)


def test_legacy_consumers_check_the_history_even_with_unmarked_final_states(tmp_path, enrollment_run):
    students, _, records, history, network = enrollment_run
    _, states, _ = SimulationEngine(ODLEnvironment(), seed=42).run(students)
    pipeline = SynthEdPipeline(config=PipelineConfig(output_dir=None))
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


def test_oulad_preflight_refuses_enrollment_states(tmp_path, enrollment_run):
    students, engine, records, states, _ = enrollment_run
    output = tmp_path / "output"
    exporter = OuladExporter(str(output))
    with pytest.raises(ValueError, match="model_enrollment"):
        exporter.export_all(students, records, states, engine.env)
    assert not output.exists()


def test_direct_course_export_checks_every_term_before_creating_output(tmp_path, enrollment_run):
    students, _, _, states, _ = enrollment_run
    _, legacy, _ = SimulationEngine(ODLEnvironment(), seed=42).run(students)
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
