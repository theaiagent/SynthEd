"""Migration warnings for legacy GPA settings and descriptive age references."""
import json
from pathlib import Path
import warnings

import pytest

from synthed.pipeline_config import PipelineConfig
from synthed.validation import ReferenceStatistics, SyntheticDataValidator


@pytest.mark.parametrize("legacy", [
    {"gpa_mean": 2.8}, {"gpa_std": 0.5}, {"gpa_mean": 2.8, "gpa_std": 0.5},
])
def test_old_gpa_fields_alone_warn_and_leave_the_prior_row_unchanged(legacy):
    with pytest.warns(UserWarning, match="gpa_distribution") as caught:
        ref = ReferenceStatistics(**legacy)
    assert len(caught) == 1
    for name in ("gpa_mean", "gpa_std", "prior_gpa_mean", "prior_gpa_std"):
        assert name in str(caught[0].message)
    assert all(getattr(ref, field) == value for field, value in legacy.items())
    students = [{"prior_gpa": value} for value in (0.0, 2.0, 3.5, 4.0)]
    row = SyntheticDataValidator(ref)._validate_academic(students, [])[0]
    assert row == SyntheticDataValidator()._validate_academic(students, [])[0]


def test_legacy_saved_references_warn_on_load(tmp_path):
    saved = {"gpa_mean": 2.8, "gpa_std": 0.5}
    filename = tmp_path / "reference.json"
    filename.write_text(json.dumps(saved))
    with pytest.warns(UserWarning, match="gpa_distribution"):
        ref = ReferenceStatistics.from_json(str(filename))
    with pytest.warns(UserWarning, match="gpa_distribution"):
        assert PipelineConfig.from_dict({"reference_stats": saved}).reference_stats == ref


@pytest.mark.parametrize("prior", [
    {"prior_gpa_mean": 2.3}, {"prior_gpa_std": 0.8},
    {"prior_gpa_mean": 2.6, "prior_gpa_std": 0.7},
])
def test_explicit_prior_fields_silence_the_migration_warning(prior):
    with warnings.catch_warnings():
        warnings.simplefilter("error", UserWarning)
        ReferenceStatistics(gpa_mean=2.8, gpa_std=0.5, **prior)


def test_direct_reference_edits_warn_only_when_the_value_changes():
    ref = ReferenceStatistics()
    with pytest.warns(UserWarning, match="gpa_distribution"):
        ref.gpa_mean = 2.8
    with warnings.catch_warnings():
        warnings.simplefilter("error", UserWarning)
        ref.gpa_mean = 2.8
        ref.age_std = 8.0
        ref.prior_gpa_std = 0.8
        ref.gpa_std = 0.5


@pytest.mark.parametrize("edit", [None, "age_mean", "age_std"])
def test_shipped_config_warns_only_for_an_actual_age_change(edit):
    path = Path(__file__).resolve().parents[1] / "configs" / "default.json"
    settings = json.loads(path.read_text())["reference_statistics"]
    if edit:
        settings[edit] += 1
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", UserWarning)
        ref = ReferenceStatistics(**settings)
    assert len(caught) == int(edit is not None)
    if edit:
        assert "age_mean" in str(caught[0].message) and "age_std" in str(caught[0].message)
        assert getattr(ref, edit) == settings[edit]


def test_default_saved_config_restores_quietly():
    saved = json.loads(json.dumps(PipelineConfig().to_dict()))
    with warnings.catch_warnings():
        warnings.simplefilter("error", UserWarning)
        PipelineConfig.from_dict(saved)
