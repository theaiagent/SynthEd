"""Reconcile documented parameter identities with source and archived measurements."""
from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_theory_matches_the_transactional_distance_equation():
    text = (ROOT / "docs/THEORY.md").read_text(encoding="utf-8")
    assert "Course structure and dialogue interact with learner autonomy" not in text
    assert "instructor_responsiveness" in text


def test_constants_and_defaults_are_read_without_importing(tmp_path):
    from scripts.inventory_model_parameters import collect_parameters

    source = tmp_path / "model.py"
    source.write_text("""
raise RuntimeError("do not execute me")
class A:
    _WEIGHT = 0.25
    _RANGE = {"a/b": {"~other": -1}}
    _TOTAL = _WEIGHT * 2
class B:
    _WEIGHT: float = 0.75
class Status(IntEnum):
    READY = 1
_NODES, _WEIGHTS = quadrature()
@dataclass(frozen=True)
class Config:
    seed: int = 0
    groups: dict = field(default_factory=lambda: {"x": 0.5})
""", encoding="utf-8")
    values = {r["key"]: r for r in collect_parameters(tmp_path)}
    assert values["model.py::A::_WEIGHT"]["code_value"] == 0.25
    assert values["model.py::B::_WEIGHT"]["code_value"] == 0.75
    assert values["model.py::Status::READY"]["role"] == "operational"
    assert values["model.py::module::_WEIGHTS"]["expression"] == "quadrature()[1]"
    assert values["model.py::A::_RANGE/a~1b/~0other"]["code_value"] == -1
    assert values["model.py::A::_TOTAL"]["expression"] == "_WEIGHT * 2"
    assert values["model.py::A::_TOTAL"]["code_value"] is None
    assert values["model.py::Config::seed"]["role"] == "operational"
    assert values["model.py::Config::groups/x"]["code_value"] == 0.5
    source.write_text("\n\n" + source.read_text(encoding="utf-8"), encoding="utf-8")
    assert collect_parameters(tmp_path) == list(values.values())


def test_parse_failure_is_visible(tmp_path):
    from scripts.inventory_model_parameters import collect_parameters

    (tmp_path / "broken.py").write_text("class Broken(:", encoding="utf-8")
    with pytest.raises(SyntaxError, match="broken.py"):
        collect_parameters(tmp_path)


def test_nested_configuration_roles_and_overrides():
    from scripts.inventory_model_parameters import collect_parameters

    rows = {r["key"]: r for r in collect_parameters(ROOT)}
    profile = "synthed/benchmarks/profiles.py::module::PROFILES/default/"
    assert rows[profile + "n_students"]["role"] == "operational"
    assert rows[profile + "environment/total_weeks"]["unit"] == "weeks"
    assert rows[profile + "reference_stats/age_mean"]["unit"] == "years"
    assert rows[profile + "reference_stats/gpa_mean"]["source_type"] == "empirical"
    assert rows["synthed/agents/persona.py::PersonaConfig::gender_distribution/male"]["source_type"] == "assumption"
    assert rows["synthed/simulation/engine_config.py::EngineConfig::_GPA_SCALE"]["kind"] == "config_default"
    course = "synthed/simulation/environment.py::ODLEnvironment::_default_courses/MATH201/"
    assert rows[course + "difficulty"]["code_value"] == 0.6
    assert rows[course + "assignment_weeks/1"]["unit"] == "weeks"
    assert rows[course + "has_live_sessions"]["code_value"] is False
    events = "synthed/agents/backstory_templates.py::module::_LIFE_EVENTS/"
    assert rows[events + "job_loss/weight"]["code_value"] == 1.2
    bounds = "synthed/analysis/sobol_sensitivity.py::module::SOBOL_PARAMETER_SPACE/"
    assert rows[bounds + "config.employment_rate/lower"]["code_value"] == 0.40
    assert rows[bounds + "config.financial_stress_mean/bounds"]["expression"] == "STRESS_MEAN_RANGE"


def test_validation_assumptions_are_distinct_from_numeric_and_reporting_settings():
    from scripts.inventory_model_parameters import collect_parameters

    rows = {r["key"]: r for r in collect_parameters(ROOT)}
    for name, unit in (
        ("_DROPOUT_RATE_TOLERANCE", "absolute fraction"),
        ("_GPA_MEAN_TOLERANCE", "relative error"),
        ("_ENGAGEMENT_CV_TOLERANCE", "relative error"),
    ):
        setting = rows[f"synthed/analysis/oulad_validator.py::module::{name}"]
        assert setting["source_type"] == "assumption"
        assert setting["status"] == "unverified"
        assert setting["unit"] == unit
    assert rows["synthed/simulation/grading.py::module::_CUTOFF_TOLERANCE"]["role"] == "operational"
    assert rows["synthed/validation/types.py::ValidationResult::passed"]["role"] == "operational"
    assert rows["synthed/simulation/grading.py::module::_MIN_T_SCORE_N"]["unit"] == "participants"
    assert rows["synthed/simulation/semester.py::SemesterCarryOverConfig::dropout_phase_regression"]["unit"] == "phase steps"
    assert rows["synthed/simulation/engine_config.py::EngineConfig::_LOGIN_DURATION_STD"]["unit"] == "minutes"
    assert not any(k.startswith("synthed/doc_facts.py::") for k in rows)


def test_a_repeated_table_cannot_replace_a_previous_point(tmp_path):
    from scripts.inventory_model_parameters import collect_parameters

    point = "CALIBRATION_DATA = [CalibrationPoint(1, rate, mean, 10, 2)]\n"
    (tmp_path / "model.py").write_text(point * 2, encoding="utf-8")
    with pytest.raises(ValueError, match="Duplicate key"):
        collect_parameters(tmp_path)


def test_inventory_is_complete_and_current():
    from scripts.inventory_model_parameters import build_inventory, collect_parameters

    archived = json.loads((ROOT / "docs/measurements/parameter-provenance.json").read_text(encoding="utf-8"))
    assert archived == build_inventory(ROOT)
    text = (ROOT / "docs/PARAMETER_PROVENANCE.md").read_text(encoding="utf-8")
    summary = archived["summary"]
    for field, phrase in [
        ("parameters", "parameter records"), ("claims", "claims"),
        ("theory_class_constants", "theory class constants"),
        ("unverified_parameters", "parameters remain unverified"),
        ("unverified_claims", "unverified claims"),
    ]:
        assert f"**{summary[field]} {phrase}**" in text
    rows = archived["parameters"]
    assert [r["key"] for r in rows] == sorted({r["key"] for r in collect_parameters(ROOT)})
    fields = set("key code_value unit role source_type source_url doi locator population_context "
                 "mapping_note evidence_artifact verified_at status".split())
    for record in rows + archived["claims"]:
        assert fields <= record.keys()
        assert record["status"] in {"verified", "unverified", "partial"}
        assert record["source_type"] in {"empirical", "calibrated", "assumption", "operational"}
        assert record["mapping_note"]
        if record["status"] == "verified":
            assert record["verified_at"] and record["locator"]
            assert record["source_url"] or record["evidence_artifact"]
    withdrawals = [r for r in rows if r["key"].endswith("::unavoidable_withdrawal_rate")
                   or "::UnavoidableWithdrawal::_EVENT_WEIGHTS/" in r["key"]]
    assert len(withdrawals) == 8
    assert all(r["source_type"] == "assumption" and r["status"] == "unverified" for r in withdrawals)
    assert any(r["key"].endswith("::EngineConfig::_GPA_SCALE") for r in rows)
    assert any(r["key"].endswith("::ReferenceStatistics::prior_gpa_mean") for r in rows)
    for file in ["README.md", "docs/GUIDE.md", "docs/THEORY.md"]:
        assert "PARAMETER_PROVENANCE.md" in (ROOT / file).read_text(encoding="utf-8")


@pytest.fixture
def evidence(tmp_path):
    """Retain the archived manifest formats with a one-seed fit and holdout."""
    (tmp_path / "calibration.py").write_text(
        "LEGACY_CALIBRATION_DATA = (CalibrationPoint(2, 0.1, 0.3, 10, 1),)\n"
        "CALIBRATION_DATA = (CalibrationPoint(2, 0.1, 0.4, 10, 1),)\n",
        encoding="utf-8",
    )
    for folder, enabled in (("", True), ("legacy", False)):
        path = tmp_path / "docs" / "measurements" / folder
        path.mkdir(parents=True, exist_ok=True)
        curve, holdout = [json.loads((ROOT / "docs/measurements" / folder / file).read_text(encoding="utf-8"))
                          for file in ("dropout-horizons.json", "dropout-targeting-holdout.json")]
        terms = [{"semester": i, "dropped": count} for i, count in enumerate((2, 1, 0, 0), 1)]
        if enabled:
            for term, count in zip(terms, (2, 4, 4, 4)):
                term.update(enrolled=10 - count, withdrawn=term["dropped"], removed=0,
                            not_registered=count - term["dropped"], dropouts=count, dropout_rate=count / 10)
            curve.update(expected_runs=1, completed_runs=1)
            holdout.update(expected_runs=3, completed_runs=3)
        curve.update(seeds=[42], base_rates=[0.1], n_students=10,
                     runs=[dict(base_rate=0.1, seed=42, n_students=10, semesters=terms)])
        text = json.dumps(curve)
        (path / "dropout-horizons.json").write_text(text, encoding="utf-8")
        holdout.update(seeds=[142], n_students=10, curve_sha256=hashlib.sha256(text.encode()).hexdigest(),
                       runs=[dict(n_semesters=n, seed=142, n_students=10, semesters=terms[:n],
                                  dropout_targeting=dict(n_semesters=n, target_range=[0.3, 0.45],
                                                         actual_dropout_rate=0.2 if n == 1 else 0.4,
                                                         target_achieved=n != 1))
                             for n in (1, 2, 4)])
        (path / "dropout-targeting-holdout.json").write_text(
            json.dumps(holdout), encoding="utf-8",
        )
    return tmp_path


def test_multiple_tables_use_separate_evidence_and_dropout_definitions(evidence):
    from scripts.inventory_model_parameters import collect_parameters

    rows = [row for row in collect_parameters(evidence) if row["kind"] == "table_point"]
    assert {row["unit"] for row in rows} == {"current fraction", "cumulative fraction"}
    assert len({row["evidence_artifact"]["sha256"] for row in rows}) == 2
    for row in rows:
        artifact = row["evidence_artifact"]
        text = (evidence / artifact["holdout_path"]).read_text(encoding="utf-8")
        assert artifact["holdout_sha256"] == hashlib.sha256(text.encode()).hexdigest()
        assert artifact["target_range"] == [0.3, 0.45]


def _break_manifests(curve, holdout):
    for archive in (curve, holdout):
        archive["source_sha256"]["synthed/calibration.py"] = "bad"


def _change_holdout_model(curve, holdout):
    # The new fingerprint is internally consistent but belongs to a different model.
    holdout["calibration_without_table_sha256"] = "b" * 64
    manifest = {**curve["source_sha256"], "synthed/calibration.py": "b" * 64}
    holdout["model_sha256"] = hashlib.sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()


@pytest.mark.parametrize("folder,change", [
    pytest.param("", lambda c, h: c["runs"][0]["semesters"][0].update(enrolled=0), id="fit-enrolled"),
    pytest.param("", lambda c, h: c["runs"][0]["semesters"][1].update(dropout_rate=0.5), id="fit-rate"),
    pytest.param("", lambda c, h: h["runs"][1]["semesters"][0].update(dropouts=3), id="holdout-intermediate"),
    pytest.param("", lambda c, h: h["runs"][0]["semesters"][0].update(removed=False), id="holdout-boolean"),
    pytest.param("", lambda c, h: h["runs"][0]["semesters"][0].update(dropout_rate=0.3), id="holdout-rate"),
    pytest.param("", _change_holdout_model, id="different-model"),
    pytest.param("", lambda c, h: c["config"].update(model_enrollment=False), id="fit-policy"),
    pytest.param("legacy", lambda c, h: h["config"].update(model_enrollment=True), id="holdout-policy"),
    pytest.param("", lambda c, h: c.update(complete=False), id="checkpoint"),
    pytest.param("", lambda c, h: c.update(base_rates=[0.1, 0.2]), id="missing-rate"),
    pytest.param("", lambda c, h: h.update(completed_runs=2), id="partial-holdout"),
    pytest.param("legacy", lambda c, h: h.update(runs=[]), id="empty-holdout"),
    pytest.param("", lambda c, h: h.update(seeds=[142, 142]), id="duplicate-seed"),
    pytest.param("", lambda c, h: h.update(seeds=[42]), id="overlap"),
    pytest.param("", lambda c, h: h["runs"][0].update(seed=143), id="run-seed"),
    pytest.param("", lambda c, h: h["runs"][0].update(n_students=20), id="sample-size"),
    pytest.param("", lambda c, h: h["runs"][0]["dropout_targeting"].update(target_range=[0.1, 0.2]), id="target"),
    pytest.param("", lambda c, h: h.update(source_sha256={}), id="source"),
    pytest.param("", lambda c, h: h.update(dependency_sha256="0" * 64), id="dependency"),
    pytest.param("legacy", lambda c, h: c["runs"][0]["semesters"][1].update(dropped=True), id="boolean-count"),
    pytest.param("legacy", lambda c, h: h["config"].update(seed=999), id="configuration"),
    pytest.param("legacy", _break_manifests, id="manifest"),
    pytest.param("", lambda c, h: c["runs"][0]["semesters"].pop(), id="truncated-fit"),
])
def test_inconsistent_evidence_is_rejected(evidence, folder, change):
    from scripts.inventory_model_parameters import collect_parameters

    path = evidence / "docs/measurements" / folder
    fit = path / "dropout-horizons.json"
    check = path / "dropout-targeting-holdout.json"
    curve, holdout = (json.loads(f.read_text(encoding="utf-8")) for f in (fit, check))
    change(curve, holdout)
    text = json.dumps(curve)
    fit.write_text(text, encoding="utf-8")
    holdout["curve_sha256"] = hashlib.sha256(text.encode()).hexdigest()
    check.write_text(json.dumps(holdout), encoding="utf-8")
    with pytest.raises(ValueError):
        collect_parameters(evidence)


def test_stale_holdout_digest_is_rejected(evidence):
    from scripts.inventory_model_parameters import collect_parameters

    fit = evidence / "docs/measurements/dropout-horizons.json"
    fit.write_text(fit.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="provenance"):
        collect_parameters(evidence)


def test_every_curve_point_is_backed_by_independent_archived_counts():
    from scripts.inventory_model_parameters import collect_parameters

    rows = [r for r in collect_parameters(ROOT) if r["kind"] == "table_point"]
    tree = ast.parse((ROOT / "synthed/calibration.py").read_text(encoding="utf-8"))
    tables = [node.value for node in tree.body if isinstance(node, ast.AnnAssign)
              and node.target.id in ("CALIBRATION_DATA", "LEGACY_CALIBRATION_DATA")]
    assert len(rows) == sum(len(table.elts) for table in tables) > 0
    assert all(r["source_type"] == "calibrated" and r["status"] == "verified" for r in rows)
    assert all(r["evidence_artifact"]["sha256"] and r["evidence_artifact"]["target"]
               and r["evidence_artifact"]["fit_seeds"] and r["evidence_artifact"]["holdout_seeds"]
               for r in rows)
