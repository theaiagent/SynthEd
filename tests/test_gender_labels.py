"""Gender labels other than male and female in the OULAD export and the report chart."""

from __future__ import annotations

import pytest

from synthed.agents.persona import PersonaConfig, StudentPersona
from synthed.data_output.oulad_exporter import OuladExporter
from synthed.data_output.oulad_mappings import gender_to_oulad
from synthed.pipeline import SynthEdPipeline
from synthed.pipeline_config import PipelineConfig
from synthed.simulation.engine import SimulationEngine
from synthed.simulation.environment import ODLEnvironment

_SEEDS = (42, 7, 123)
_THREE = {"male": 0.4, "female": 0.4, "nonbinary": 0.2}
_SHORT = {"M": 0.3, "F": 0.7}


@pytest.mark.parametrize("label", ["M", "F", "Male", "nonbinary", "", None])
def test_mapping_refuses_a_label_without_an_oulad_value(label):
    with pytest.raises(ValueError, match="gender"):
        gender_to_oulad(label)


@pytest.mark.parametrize("distribution", [_THREE, _SHORT])
def test_configuration_with_oulad_export_refuses_other_labels(distribution):
    persona = PersonaConfig(gender_distribution=distribution)
    assert PipelineConfig(persona_config=persona).persona_config is persona
    with pytest.raises(ValueError, match="gender_distribution.*OULAD"):
        PipelineConfig(persona_config=persona, export_oulad=True)


def test_configuration_with_oulad_export_accepts_a_label_nobody_can_have():
    persona = PersonaConfig(gender_distribution={"male": 0.5, "female": 0.5, "nonbinary": 0.0})
    assert PipelineConfig(persona_config=persona, export_oulad=True).export_oulad


def test_exporter_refuses_another_label_before_it_writes(tmp_path):
    student = StudentPersona(id="s", gender="nonbinary")
    environment = ODLEnvironment()
    records, states, _ = SimulationEngine(environment, seed=42).run([student])

    with pytest.raises(ValueError, match="'nonbinary'"):
        OuladExporter(str(tmp_path)).export_all([student], records, states, environment)

    assert not any(tmp_path.iterdir())


@pytest.mark.parametrize("seed", _SEEDS)
@pytest.mark.parametrize("distribution", [_THREE, _SHORT])
def test_chart_shows_every_category_of_the_run(distribution, seed, tmp_path):
    pytest.importorskip("plotly")
    from synthed.report.charts import gender_distribution_chart

    pipeline = SynthEdPipeline(config=PipelineConfig(
        persona_config=PersonaConfig(gender_distribution=distribution),
        seed=seed, output_dir=str(tmp_path),
    ))
    students = pipeline.factory.generate_population(200)
    [bars] = gender_distribution_chart(pipeline.factory.population_summary(students)).data

    counts = {label: sum(s.gender == label for s in students) for label in distribution}
    named = {"male": "Male", "female": "Female"}
    assert dict(zip(bars.x, bars.y)) == {named.get(k, k): n for k, n in counts.items()}


def test_chart_of_one_category_draws_no_other_bar():
    pytest.importorskip("plotly")
    from synthed.report.charts import gender_distribution_chart

    [bars] = gender_distribution_chart(
        {"gender_distribution": {"female": 1.0}, "total_students": 10}, lang="tr",
    ).data
    assert (tuple(bars.x), tuple(bars.y)) == (("Kadın",), (10,))


@pytest.mark.parametrize("lang,other", [("en", "Male"), ("tr", "Erkek")])
def test_chart_keeps_a_category_apart_from_a_translated_one(lang, other):
    pytest.importorskip("plotly")
    from synthed.report.charts import gender_distribution_chart

    [bars] = gender_distribution_chart(
        {"gender_distribution": {"male": 0.4, other: 0.6}, "total_students": 10}, lang=lang,
    ).data
    assert dict(zip(bars.x, bars.y)) == {f"{other} (male)": 4, other: 6}
